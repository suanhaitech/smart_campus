"""预处理应用用例；运行状态与指针由编排模块管理。"""
from __future__ import annotations
from campus_traffic.file_io import filesystem_path
import logging
from dataclasses import dataclass
from pathlib import Path
from .diagnostics import PreprocessingError, make_issue, require_valid
LOGGER = logging.getLogger(__name__)

@dataclass(frozen=True)
class SpatialInputs:
    locations: Path
    road_nodes: Path
    road_edges: Path
    xiaobai_stops: Path

@dataclass(frozen=True)
class CourseInputs:
    course_schedule: Path
    student_data: Path
    student_sheet: str = 'sheet1'

@dataclass(frozen=True)
class SpatialArtifacts:
    directory: Path

    @property
    def locations(self) -> Path:
        return self.directory / 'locations.geojson'

    @property
    def paths(self) -> tuple[Path, ...]:
        from .write_data_outputs import SPATIAL_FILES
        return tuple((self.directory / name for name in SPATIAL_FILES))

@dataclass(frozen=True)
class CourseArtifacts:
    directory: Path

    @property
    def paths(self) -> tuple[Path, ...]:
        from .write_data_outputs import COURSE_FILES
        return tuple((self.directory / name for name in COURSE_FILES))

def _check_destination(inputs: SpatialInputs | CourseInputs, output_dir: Path) -> None:
    from dataclasses import fields
    destination = output_dir.resolve()
    for field in fields(inputs):
        value = getattr(inputs, field.name)
        if isinstance(value, Path) and value.resolve().is_relative_to(destination):
            raise ValueError(f'输出目录不能包含原始输入：{destination}')

def prepare_spatial_data(inputs: SpatialInputs, output_dir: Path) -> SpatialArtifacts:
    from . import build_spatial_catalogs as spatial
    from .read_source_data import read_spatial_sheet
    from .write_data_outputs import write_geojson, write_frame
    _check_destination(inputs, output_dir)
    filesystem_path(output_dir).mkdir(parents=True, exist_ok=True)
    locations, by_id, _ = spatial.build_locations(read_spatial_sheet(inputs.locations, spatial.LOCATION_COLUMNS), source_name=inputs.locations.name)
    nodes, coordinates, _ = spatial.build_road_nodes(read_spatial_sheet(inputs.road_nodes, spatial.ROAD_NODE_COLUMNS), source_name=inputs.road_nodes.name)
    edges, _, _ = spatial.build_road_edges(coordinates, read_spatial_sheet(inputs.road_edges, spatial.ROAD_EDGE_COLUMNS), source_name=inputs.road_edges.name)
    stop_frame = read_spatial_sheet(inputs.xiaobai_stops, [*spatial.XIAOBAI_STOP_COLUMNS, '映射道路经纬度'])
    stops, _, _ = spatial.build_xiaobai_stops(by_id, stop_frame, source_name=inputs.xiaobai_stops.name)
    positions = spatial.build_station_road_positions(stop_frame, stops)
    write_frame(positions, output_dir / 'station_road_positions.csv')
    for name, document in [('locations', locations), ('road-nodes', nodes), ('road-edges', edges), ('xiaobai-stops', stops)]:
        write_geojson(document, output_dir / (name + '.geojson'))
    return SpatialArtifacts(output_dir)

def prepare_course_data(inputs: CourseInputs, spatial_artifacts: SpatialArtifacts, output_dir: Path) -> CourseArtifacts:
    import pandas as pd
    from . import clean_course_schedule as clean
    from . import build_dorm_distribution as housing
    from . import match_locations as locations
    from . import build_class_timeline as timeline
    from . import build_course_flows as flows
    from .read_source_data import load_schedule, load_student_data, load_location_catalog
    from .write_data_outputs import write_frame, append_validation_report
    _check_destination(inputs, output_dir)
    filesystem_path(output_dir).mkdir(parents=True, exist_ok=True)
    report = output_dir / 'reports/validation_report.csv'
    append_validation_report(report, [])
    current_step = 'course_schedule_location_filter'
    try:
        LOGGER.info('开始子步骤：%s', current_step)
        schedule = load_schedule(inputs.course_schedule, 'Sheet1')
        require_valid(clean.validate_schema(schedule))
        require_valid(clean.validate_required_values(schedule))
        failed = clean.identify_failed_families(schedule)
        result = clean.filter_invalid_locations(schedule, failed)
        exclusions = clean.build_exclusion_report(schedule, result)
        require_valid(clean.validate_filter_result(schedule, failed, result, exclusions))
        cleaned = result.cleaned
        write_frame(cleaned, output_dir / 'intermediate/course_schedule_cleaned.csv')
        write_frame(exclusions, output_dir / 'reports/course_schedule_exclusions.csv')
        append_validation_report(report, clean.build_validation_exclusions(exclusions))
        LOGGER.info('完成子步骤：%s', current_step)
        current_step = 'class_dorm_distribution'
        LOGGER.info('开始子步骤：%s', current_step)
        catalog = load_location_catalog(spatial_artifacts.locations)
        students = load_student_data(inputs.student_data, inputs.student_sheet)
        require_valid(housing.validate_input_schema(students))
        selected = housing.normalize_students(students, catalog.dormitories)
        require_valid(housing.validate_required_values(selected, frozenset(catalog.dormitories)))
        dorm = housing.build_class_dorm_distribution(selected)
        require_valid(housing.validate_distribution(selected, dorm))
        write_frame(dorm, output_dir / 'intermediate/class_dorm_distribution.csv')
        LOGGER.info('完成子步骤：%s', current_step)
        current_step = 'location_mapping'
        LOGGER.info('开始子步骤：%s', current_step)
        require_valid(locations.validate_input_schema(cleaned, dorm))
        require_valid(locations.validate_input_values(cleaned, dorm))
        teaching = locations.extract_teaching_locations(cleaned)
        dorm_names = locations.extract_dormitory_locations(dorm)
        teaching_map, teaching_unmatched, teaching_issues = locations.map_teaching_locations(teaching, catalog)
        dorm_map, dorm_unmatched, dorm_issues = locations.map_dormitory_locations(dorm_names, catalog)
        if teaching_issues or dorm_issues:
            write_frame(pd.concat([teaching_unmatched, dorm_unmatched], ignore_index=True).loc[:, list(locations.UNMAPPED_COLUMNS)], output_dir / 'reports/unmapped_locations.csv')
            require_valid([*teaching_issues, *dorm_issues])
        mapping, issues = locations.combine_location_mappings(teaching_map, dorm_map)
        require_valid([*issues, *locations.validate_location_mapping(mapping, teaching, dorm_names, catalog)])
        write_frame(mapping, output_dir / 'intermediate/location_mapping.csv')
        LOGGER.info('完成子步骤：%s', current_step)
        current_step = 'class_schedule_timeline'
        LOGGER.info('开始子步骤：%s', current_step)
        require_valid(timeline.validate_input_schema(cleaned, mapping, dorm))
        require_valid(timeline.validate_input_integrity(cleaned, mapping, dorm))
        counts = timeline.build_class_student_counts(dorm)
        mapped = timeline.map_course_locations(cleaned, mapping)
        split = timeline.split_classes(mapped)
        match = split[['class_name']].drop_duplicates().copy()
        match['class_size'] = match.class_name.map(counts)
        write_frame(match, output_dir / 'reports/class_matching_report.csv')
        comparison = split.assign(actual=split.class_name.map(counts)).groupby('session_id').agg(
            enrolled=('scheduled_student_count','first'), administrative=('actual','sum')).reset_index()
        comparison['difference'] = pd.to_numeric(comparison.enrolled) - comparison.administrative
        write_frame(comparison, output_dir / 'reports/student_count_comparison.csv')
        expanded, invalid_weeks = timeline.expand_weeks(split)
        expanded = timeline.map_course_times(expanded)
        from campus_traffic.contracts import WEEKS
        if not expanded.week.isin(WEEKS).all():
            raise ValueError("课表周次超出当前学期配置")
        summary = dict(sessions=len(cleaned), lessons=int((pd.to_numeric(cleaned.end_week) -
                       pd.to_numeric(cleaned.start_week) + 1).sum()), students=len(students),
                       classes=len(counts), scheduled_classes=len(match), buildings=len(teaching))
        write_frame(pd.DataFrame([summary]), output_dir / 'reports/input_summary.csv')
        unmatched = timeline.identify_unmatched_classes(expanded, counts)
        conflicts = timeline.identify_schedule_conflicts(expanded)
        exclusions, mask = timeline.build_exclusion_report(expanded, invalid_weeks, unmatched, conflicts)
        valid = timeline.build_valid_timeline(expanded, mask, counts)
        write_frame(conflicts.report, output_dir / 'reports/course_conflict_report.csv')
        cross = valid.start_slot.map(timeline.PERIOD_BY_START_SLOT) != valid.end_slot.map(timeline.PERIOD_BY_START_SLOT)
        write_frame(valid.loc[cross, ['session_id','week','day_of_week','class_name','start_slot','end_slot']],
                    output_dir / 'reports/cross_period_courses.csv')
        valid = timeline.split_periods(valid)
        internal = timeline.assign_movement_types(timeline.assign_next_courses(valid))
        require_valid(timeline.validate_timeline(internal, expanded, int(mask.sum()), counts))
        classes = timeline.finalize_timeline(internal)
        write_frame(classes, output_dir / 'intermediate/class_schedule_timeline.csv')
        write_frame(exclusions, output_dir / 'reports/class_schedule_timeline_exclusions.csv')
        append_validation_report(report, timeline.build_validation_exclusions(exclusions))
        LOGGER.info('完成子步骤：%s', current_step)
        current_step = 'final_flow_tables'
        LOGGER.info('开始子步骤：%s', current_step)
        require_valid(flows.departure_validate_input_schemas(classes, dorm, mapping))
        require_valid([*flows.departure_validate_timeline(classes), *flows.departure_validate_dorm_distribution(dorm), *flows.departure_validate_location_mapping(mapping)])
        numeric_classes, numeric_dorm = flows.departure_prepare_numeric_inputs(classes, dorm)
        totals = housing.build_class_dorm_totals(numeric_dorm)
        departures = flows.departure_identify_courses_departing_from_dormitory(numeric_classes)
        require_valid([*flows.departure_validate_return_dormitory_counts(numeric_classes, totals), *flows.departure_validate_dormitory_departure_counts(departures, totals), *flows.departure_validate_timeline_locations(numeric_classes, mapping), *flows.departure_validate_dormitory_locations(totals, mapping)])
        teaching_releases = flows.departure_build_building_release_events(numeric_classes)
        next_flows = flows.departure_build_next_class_flows(numeric_classes)
        returns = flows.departure_build_return_dormitory_flows(numeric_classes, totals, mapping)
        departures = flows.departure_build_dormitory_departure_flows(departures, totals, mapping)
        releases = flows.departure_combine_release_events(teaching_releases, flows.departure_build_dormitory_release_events(departures))
        post = flows.departure_combine_post_class_flows(next_flows, returns, departures)
        require_valid([*flows.departure_validate_release_events(numeric_classes, releases, departures), *flows.departure_validate_post_class_flows(post), *flows.departure_validate_event_flow_conservation(numeric_classes, releases, post)])
        write_frame(releases, output_dir / 'final/building_release_events.csv')
        write_frame(post, output_dir / 'final/post_class_flows.csv')
        LOGGER.info('完成子步骤：%s', current_step)
        current_step = 'building_entry_tables'
        LOGGER.info('开始子步骤：%s', current_step)
        require_valid(flows.arrival_validate_input_schemas(classes, dorm, mapping, releases, post))
        require_valid([*flows.arrival_validate_timeline_keys(classes), *flows.arrival_validate_dorm_distribution(dorm), *flows.arrival_validate_location_mapping(mapping), *flows.arrival_validate_release_events(releases), *flows.arrival_validate_post_class_flows(post), *flows.arrival_validate_locations_against_mapping(classes, releases, post, mapping)])
        classes, dorm, releases, post = flows.arrival_prepare_numeric_inputs(classes, dorm, releases, post)
        mapped_dorms, issues = flows.arrival_map_dormitory_locations(totals, mapping)
        require_valid(issues)
        entries = flows.arrival_classify_course_entries(flows.arrival_identify_previous_consecutive_courses(classes))
        if not set(entries.entry_source_type).issubset(flows.arrival_ALLOWED_ENTRY_TYPES):
            require_valid([make_issue(stage=current_step, record_type='course_entry', error_type='entry_event_count_mismatch', error_message='课程进入分类包含未知类型', action='stop_generation')])
        require_valid(flows.arrival_validate_class_level_conservation(entries, mapped_dorms))
        teaching_entries = flows.arrival_build_building_entry_events(entries)
        other = flows.arrival_build_other_building_entry_flows(entries)
        from_dorm = flows.arrival_build_dormitory_entry_flows(entries, mapped_dorms)
        returns = flows.arrival_build_return_dormitory_entry_flows(entries, mapped_dorms)
        events = flows.arrival_combine_entry_events(teaching_entries, flows.arrival_build_dormitory_arrival_events(returns))
        pre = flows.arrival_combine_pre_class_flows(other, from_dorm, returns)
        require_valid([*flows.arrival_validate_entry_event_conservation(entries, events, pre, returns), *flows.arrival_validate_pre_class_flows(pre), *flows.arrival_validate_against_release_events(events, releases, entries), *flows.arrival_validate_against_post_class_flows(pre, post), *flows.arrival_validate_class_period_conservation(entries), *flows.arrival_validate_global_conservation(entries, events, pre, releases, post)])
        write_frame(events, output_dir / 'final/building_entry_events.csv')
        write_frame(pre, output_dir / 'final/pre_class_flows.csv')
        LOGGER.info('完成子步骤：%s', current_step)
    except Exception as error:
        issues = error.issues if isinstance(error, PreprocessingError) else [make_issue(stage=current_step, record_type='processing', error_type='processing_error', error_message=str(error), action='stop_generation')]
        append_validation_report(report, issues)
        LOGGER.error('失败子步骤：%s', current_step)
        if isinstance(error, PreprocessingError):
            raise
        raise PreprocessingError(issues) from error
    return CourseArtifacts(output_dir)


def validate_written_course_data(spatial_artifacts: SpatialArtifacts, course_artifacts: CourseArtifacts) -> dict:
    """复用业务校验函数，复核序列化后的产物。"""
    import pandas as pd
    from . import build_course_flows as flows
    from . import match_locations as locations
    from . import build_dorm_distribution as housing
    from .read_source_data import read_csv, load_location_catalog
    base = course_artifacts.directory
    catalog = load_location_catalog(spatial_artifacts.locations)
    mapping = read_csv(base / 'intermediate/location_mapping.csv')
    cleaned = read_csv(base / 'intermediate/course_schedule_cleaned.csv')
    classes = read_csv(base / 'intermediate/class_schedule_timeline.csv')
    dorm = read_csv(base / 'intermediate/class_dorm_distribution.csv')
    releases = read_csv(base / 'final/building_release_events.csv')
    post = read_csv(base / 'final/post_class_flows.csv')
    events = read_csv(base / 'final/building_entry_events.csv')
    pre = read_csv(base / 'final/pre_class_flows.csv')
    require_valid(locations.validate_location_mapping(mapping, locations.extract_teaching_locations(cleaned), locations.extract_dormitory_locations(dorm), catalog))
    require_valid(flows.arrival_validate_input_schemas(classes, dorm, mapping, releases, post))
    require_valid([*flows.departure_validate_timeline(classes), *flows.departure_validate_dorm_distribution(dorm), *flows.departure_validate_location_mapping(mapping), *flows.arrival_validate_timeline_keys(classes), *flows.arrival_validate_release_events(releases), *flows.arrival_validate_post_class_flows(post), *flows.arrival_validate_locations_against_mapping(classes, releases, post, mapping)])
    classes, dorm, releases, post = flows.arrival_prepare_numeric_inputs(classes, dorm, releases, post)
    for frame in [events, pre]:
        for column in frame:
            if column in ['week', 'day_of_week', 'student_count'] or column.endswith('_count'):
                frame[column] = pd.to_numeric(frame[column], errors='raise').astype('int64')
    totals = housing.build_class_dorm_totals(dorm)
    mapped, issues = flows.arrival_map_dormitory_locations(totals, mapping)
    require_valid(issues)
    entries = flows.arrival_classify_course_entries(flows.arrival_identify_previous_consecutive_courses(classes))
    require_valid([*flows.arrival_validate_class_level_conservation(entries, mapped), *flows.departure_validate_event_flow_conservation(classes, releases, post), *flows.arrival_validate_pre_class_flows(pre), *flows.arrival_validate_against_release_events(events, releases, entries), *flows.arrival_validate_against_post_class_flows(pre, post), *flows.arrival_validate_class_period_conservation(entries), *flows.arrival_validate_global_conservation(entries, events, pre, releases, post)])
    return {'timeline_rows': len(classes), 'student_count': int(dorm.student_count.sum()), 'post_flow_rows': len(post), 'pre_flow_rows': len(pre), 'post_flow_student_count': int(post.student_count.sum()), 'pre_flow_student_count': int(pre.student_count.sum())}


def validate_written_spatial_data(spatial_artifacts):
    """验收空间契约 2 的道路映射产物，不重复原始表解析。"""
    import json
    import pandas as pd
    from .build_spatial_catalogs import validate_station_road_positions
    directory=spatial_artifacts.directory
    stops=json.loads((filesystem_path(directory/'xiaobai-stops.geojson')).read_text(encoding='utf-8-sig'))
    ids=[f['properties']['stop_id'] for f in stops['features']]
    positions=validate_station_road_positions(pd.read_csv(filesystem_path(directory/'station_road_positions.csv'),encoding='utf-8-sig'),ids)
    return {'mapped_station_count':len(positions)}
