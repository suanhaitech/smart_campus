from __future__ import annotations
from campus_traffic.preprocessing.course_time_rules import START_TIME_MAP as arrival_START_TIME_MAP, END_TIME_MAP as arrival_END_TIME_MAP
import math
from typing import Sequence
import pandas as pd
from pandas.api.types import is_integer_dtype
from campus_traffic.preprocessing.diagnostics import make_issue
from campus_traffic.preprocessing.course_time_rules import COURSE_START_TO_DORMITORY_DEPARTURE_TIME, DIRECT_NEXT_START_BY_END, DIRECT_PREVIOUS_END_BY_START
from campus_traffic.preprocessing.course_time_rules import COURSE_END_TO_DORMITORY_ARRIVAL_TIME, DIRECT_END_TO_START_TIME, DIRECT_START_TO_PREVIOUS_END_TIME, DIRECT_TRANSITIONS, DORMITORY_DEPARTURE_TO_COURSE_START_TIME, PERIOD_BY_ENTRY_TIME, PERIOD_BY_RETURN_TIME, PERIOD_BY_START_SLOT, PERIOD_START_SLOTS
departure_TIMELINE_REQUIRED_COLUMNS = ('week', 'day_of_week', 'class_name', 'student_count', 'start_slot', 'end_slot', 'start_time', 'end_time', 'building_id', 'building_name', 'next_building_id', 'next_building_name', 'movement_type')
departure_TIMELINE_NON_NULL_COLUMNS = ('week', 'day_of_week', 'class_name', 'student_count', 'start_slot', 'end_slot', 'start_time', 'end_time', 'building_id', 'building_name', 'movement_type')
departure_DORM_REQUIRED_COLUMNS = ('class_name', 'dormitory_name', 'student_count')
departure_LOCATION_REQUIRED_COLUMNS = ('raw_location', 'location_id', 'location_name', 'location_type')
departure_RELEASE_COLUMNS = ('week', 'day_of_week', 'time', 'building_id', 'building_name', 'released_count', 'exit_count')
departure_FLOW_COLUMNS = ('week', 'day_of_week', 'time', 'origin_id', 'origin_name', 'destination_id', 'destination_name', 'student_count', 'flow_type')
departure_ALLOWED_MOVEMENTS = frozenset({'next_building', 'same_building', 'return_dormitory'})
departure_ALLOWED_LOCATION_TYPES = frozenset({'teaching_building', 'dormitory'})
departure_ALLOWED_FLOW_TYPES = frozenset({'from_dormitory', 'next_class', 'return_dormitory'})
departure_RELEASE_GROUP_COLUMNS = ('week', 'day_of_week', 'end_time', 'building_id', 'building_name')
departure_FLOW_GROUP_COLUMNS = ('week', 'day_of_week', 'time', 'origin_id', 'origin_name', 'destination_id', 'destination_name', 'flow_type')

def departure_validate_input_schemas(timeline_df: pd.DataFrame, dorm_df: pd.DataFrame, location_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验最终汇总和检查所需的所有字段。"""
    issues: list[dict[str, str]] = []
    for source_name, frame, required in (('timeline', timeline_df, departure_TIMELINE_REQUIRED_COLUMNS), ('dorm_distribution', dorm_df, departure_DORM_REQUIRED_COLUMNS), ('location_mapping', location_df, departure_LOCATION_REQUIRED_COLUMNS)):
        for column in required:
            if column not in frame.columns:
                issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id=f'{source_name}.{column}', error_type='missing_required_column', error_message=f'{source_name} 缺少必要字段：{column}', action='stop_generation'))
    return issues

def departure__invalid_positive_integer_mask(series: pd.Series) -> pd.Series:
    """返回空值、非有限值、非整数或非正数的记录。"""
    numeric = pd.to_numeric(series, errors='coerce')
    finite = numeric.map(lambda value: math.isfinite(value) if pd.notna(value) else False)
    return numeric.isna() | ~finite | numeric.le(0) | numeric.mod(1).ne(0)

def departure__metadata_conflicts(frame: pd.DataFrame, id_column: str, name_column: str) -> pd.Series:
    """统计每个地点标识符对应的不同名称数。"""
    return frame.groupby(id_column, dropna=False)[name_column].nunique(dropna=False)

def departure_validate_timeline(timeline_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验时间线取值、流向、人数和教学楼元数据。"""
    issues: list[dict[str, str]] = []
    for column in departure_TIMELINE_NON_NULL_COLUMNS:
        count = int(timeline_df[column].isna().sum())
        if count:
            issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id=f'timeline.{column}', error_type='missing_required_value', error_message=f'timeline 字段“{column}”存在 {count} 条空值', action='stop_generation'))
    invalid_counts = departure__invalid_positive_integer_mask(timeline_df['student_count'])
    if bool(invalid_counts.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.student_count', error_type='invalid_student_count', error_message=f'timeline 存在 {int(invalid_counts.sum())} 条无效 student_count', action='stop_generation'))
    numeric_start_slots = pd.to_numeric(timeline_df['start_slot'], errors='coerce')
    numeric_end_slots = pd.to_numeric(timeline_df['end_slot'], errors='coerce')
    invalid_start_slots = ~numeric_start_slots.isin(arrival_START_TIME_MAP)
    if bool(invalid_start_slots.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.start_slot', error_type='invalid_course_time', error_message=f'timeline 存在 {int(invalid_start_slots.sum())} 条无效 start_slot', action='stop_generation'))
    invalid_end_slots = ~numeric_end_slots.isin(arrival_END_TIME_MAP)
    if bool(invalid_end_slots.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.end_slot', error_type='invalid_course_time', error_message=f'timeline 存在 {int(invalid_end_slots.sum())} 条无效 end_slot', action='stop_generation'))
    invalid_first_time = numeric_start_slots.eq(1) & timeline_df['start_time'].ne('08:00')
    if bool(invalid_first_time.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.start_time', error_type='invalid_course_time', error_message='start_slot=1 的课程必须对应 start_time=08:00', action='stop_generation'))
    unknown_movements = sorted(set(timeline_df['movement_type'].dropna()) - departure_ALLOWED_MOVEMENTS)
    if unknown_movements:
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.movement_type', error_type='invalid_movement_type', error_message='timeline 包含未知 movement_type：' + ', '.join(unknown_movements), action='stop_generation'))
    next_rows = timeline_df['movement_type'].eq('next_building')
    same_rows = timeline_df['movement_type'].eq('same_building')
    return_rows = timeline_df['movement_type'].eq('return_dormitory')
    direct_rows = next_rows | same_rows
    invalid_direct_period = direct_rows & ~numeric_end_slots.isin(DIRECT_NEXT_START_BY_END)
    forced_returns = numeric_end_slots.isin([4, 8, 11])
    invalid_forced_return = forced_returns & ~return_rows
    if bool((invalid_direct_period | invalid_forced_return).any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.end_slot|movement_type', error_type='invalid_period_transition', error_message='阶段末不得直接转课', action='stop_generation'))
    missing_next = (next_rows | same_rows) & timeline_df[['next_building_id', 'next_building_name']].isna().any(axis=1)
    if bool(missing_next.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.next_building', error_type='missing_required_value', error_message=f'next_building 或 same_building 中存在 {int(missing_next.sum())} 条缺失下一教学楼的记录', action='stop_generation'))
    invalid_next_relation = next_rows & timeline_df['building_id'].eq(timeline_df['next_building_id'])
    if bool(invalid_next_relation.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.next_building', error_type='invalid_location_type', error_message='next_building 记录的起点与终点教学楼不得相同', action='stop_generation'))
    invalid_same_relation = same_rows & timeline_df['building_id'].ne(timeline_df['next_building_id'])
    if bool(invalid_same_relation.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.same_building', error_type='location_metadata_mismatch', error_message='same_building 记录的起点与下一教学楼必须相同', action='stop_generation'))
    invalid_return_fields = return_rows & timeline_df[['next_building_id', 'next_building_name']].notna().any(axis=1)
    if bool(invalid_return_fields.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.return_dormitory', error_type='invalid_movement_type', error_message='return_dormitory 记录的下一教学楼字段必须为空', action='stop_generation'))
    if bool(departure__metadata_conflicts(timeline_df, 'building_id', 'building_name').gt(1).any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.building_id', error_type='location_metadata_mismatch', error_message='timeline 中同一 building_id 对应多个 building_name', action='stop_generation'))
    invalid_origins = ~timeline_df['building_id'].fillna('').str.startswith('T')
    if bool(invalid_origins.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.building_id', error_type='invalid_location_type', error_message=f'timeline 存在 {int(invalid_origins.sum())} 条非教学楼起点', action='stop_generation'))
    invalid_next_ids = (next_rows | same_rows) & ~timeline_df['next_building_id'].fillna('').str.startswith('T')
    if bool(invalid_next_ids.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.next_building_id', error_type='invalid_location_type', error_message='连续下一课程的地点 ID 必须以 T 开头', action='stop_generation'))
    return issues

def departure_validate_dorm_distribution(dorm_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验宿舍分布主键和正整数人数。"""
    issues: list[dict[str, str]] = []
    for column in departure_DORM_REQUIRED_COLUMNS:
        count = int(dorm_df[column].isna().sum())
        if count:
            issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id=f'dorm_distribution.{column}', error_type='missing_required_value', error_message=f'宿舍分布字段“{column}”存在 {count} 条空值', action='stop_generation'))
    invalid_counts = departure__invalid_positive_integer_mask(dorm_df['student_count'])
    if bool(invalid_counts.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='dorm_distribution.student_count', error_type='invalid_student_count', error_message=f'宿舍分布存在 {int(invalid_counts.sum())} 条无效 student_count', action='stop_generation'))
    return issues

def departure_validate_location_mapping(location_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验映射唯一性、允许的类型和稳定的元数据。"""
    issues: list[dict[str, str]] = []
    for column in departure_LOCATION_REQUIRED_COLUMNS:
        count = int(location_df[column].isna().sum())
        if count:
            issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id=f'location_mapping.{column}', error_type='missing_required_value', error_message=f'地点映射字段“{column}”存在 {count} 条空值', action='stop_generation'))
    duplicate_raw = location_df['raw_location'].duplicated(keep=False)
    if bool(duplicate_raw.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='location_mapping.raw_location', error_type='duplicate_output_key', error_message=f'地点映射存在 {int(duplicate_raw.sum())} 条重复 raw_location', action='stop_generation'))
    unknown_types = sorted(set(location_df['location_type'].dropna()) - departure_ALLOWED_LOCATION_TYPES)
    if unknown_types:
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='location_mapping.location_type', error_type='invalid_location_type', error_message='地点映射包含未知类型：' + ', '.join(unknown_types), action='stop_generation'))
    metadata_counts = location_df.groupby('location_id', dropna=False)[['location_name', 'location_type']].apply(lambda group: len(group.drop_duplicates()))
    if bool(metadata_counts.gt(1).any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='location_mapping.location_id', error_type='location_metadata_mismatch', error_message='同一 location_id 对应多个名称或地点类型', action='stop_generation'))
    return issues

def departure_prepare_numeric_inputs(timeline_df: pd.DataFrame, dorm_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """所有输入校验通过后创建数值处理副本。"""
    timeline = timeline_df.copy()
    dorm = dorm_df.copy()
    for column in ('week', 'day_of_week', 'student_count', 'start_slot', 'end_slot'):
        timeline[column] = pd.to_numeric(timeline[column], errors='raise').astype('int64')
    dorm['student_count'] = pd.to_numeric(dorm['student_count'], errors='raise').astype('int64')
    return (timeline, dorm)

def departure_build_building_release_events(timeline_df: pd.DataFrame) -> pd.DataFrame:
    """汇总每个教学楼事件的释放人数和室外离开人数。"""
    prepared = timeline_df.loc[:, [*departure_RELEASE_GROUP_COLUMNS, 'student_count', 'movement_type']].copy()
    prepared['_exit_count'] = prepared['student_count'].where(prepared['movement_type'].ne('same_building'), 0)
    events = prepared.groupby(list(departure_RELEASE_GROUP_COLUMNS), sort=False, dropna=False).agg(released_count=('student_count', 'sum'), exit_count=('_exit_count', 'sum')).reset_index().rename(columns={'end_time': 'time'})
    events[['released_count', 'exit_count']] = events[['released_count', 'exit_count']].astype('int64')
    return events.loc[:, list(departure_RELEASE_COLUMNS)].sort_values(['week', 'day_of_week', 'time', 'building_id'], kind='mergesort', ignore_index=True)

def departure_validate_return_dormitory_counts(timeline_df: pd.DataFrame, class_dorm_totals: pd.DataFrame) -> list[dict[str, str]]:
    """对照班级宿舍人数校验每个返程事件。"""
    issues: list[dict[str, str]] = []
    class_totals = class_dorm_totals.groupby('class_name', sort=False)['student_count'].sum()
    return_rows = timeline_df.loc[timeline_df['movement_type'].eq('return_dormitory'), ['class_name', 'student_count']]
    expected = return_rows['class_name'].map(class_totals)
    missing_classes = sorted(set(return_rows.loc[expected.isna(), 'class_name'].tolist()))
    for class_name in missing_classes:
        issues.append(make_issue(stage='final_flow_tables', record_type='return_dormitory_split', source_id=str(class_name), error_type='unmatched_class_dorm_distribution', error_message=f'返回宿舍班级“{class_name}”无法关联宿舍分布', action='stop_generation'))
    mismatches = expected.notna() & expected.ne(return_rows['student_count'])
    for class_name in sorted(set(return_rows.loc[mismatches, 'class_name'].tolist())):
        issues.append(make_issue(stage='final_flow_tables', record_type='return_dormitory_split', source_id=str(class_name), error_type='class_dorm_count_mismatch', error_message=f'班级“{class_name}”的宿舍人数合计与 timeline.student_count 不一致', action='stop_generation'))
    return issues

def departure_identify_courses_departing_from_dormitory(timeline_df: pd.DataFrame) -> pd.DataFrame:
    """返回同一时段内没有直接前序课程的课程。"""
    current = timeline_df.copy()
    current['_source_row'] = range(len(current))
    current['_previous_end_slot'] = current['start_slot'].map(DIRECT_PREVIOUS_END_BY_START)
    previous = timeline_df.loc[:, ['class_name', 'week', 'day_of_week', 'end_slot']].rename(columns={'end_slot': '_previous_end_slot'})
    joined = current.merge(previous.assign(_has_previous=True), on=['class_name', 'week', 'day_of_week', '_previous_end_slot'], how='left', sort=False, validate='many_to_one')
    return joined.loc[joined['_has_previous'].isna()].sort_values('_source_row', kind='mergesort').drop(columns=['_source_row', '_previous_end_slot', '_has_previous']).reset_index(drop=True)

def departure_validate_dormitory_departure_counts(dormitory_departures: pd.DataFrame, class_dorm_totals: pd.DataFrame) -> list[dict[str, str]]:
    """对照班级总人数校验每次宿舍出发。"""
    class_totals = class_dorm_totals.groupby('class_name', sort=False)['student_count'].sum()
    expected = dormitory_departures['class_name'].map(class_totals)
    issues: list[dict[str, str]] = []
    for class_name in sorted(set(dormitory_departures.loc[expected.isna(), 'class_name'].tolist())):
        issues.append(make_issue(stage='final_flow_tables', record_type='dormitory_departure_split', source_id=str(class_name), error_type='unmatched_class_dorm_distribution', error_message=f'宿舍出发班级“{class_name}”无法关联宿舍分布', action='stop_generation'))
    mismatches = expected.notna() & expected.ne(dormitory_departures['student_count'])
    for class_name in sorted(set(dormitory_departures.loc[mismatches, 'class_name'].tolist())):
        issues.append(make_issue(stage='final_flow_tables', record_type='dormitory_departure_split', source_id=str(class_name), error_type='class_dorm_count_mismatch', error_message=f'班级“{class_name}”的宿舍人数与课程人数不一致', action='stop_generation'))
    return issues

def departure_validate_timeline_locations(timeline_df: pd.DataFrame, location_df: pd.DataFrame) -> list[dict[str, str]]:
    """确保时间线教学楼元数据与教学楼映射完全一致。"""
    teaching = location_df.loc[location_df['location_type'].eq('teaching_building'), ['location_id', 'location_name']].drop_duplicates()
    allowed_pairs = set(teaching.itertuples(index=False, name=None))
    current_pairs = set(timeline_df[['building_id', 'building_name']].itertuples(index=False, name=None))
    next_pairs = set(timeline_df.loc[timeline_df['movement_type'].isin(['next_building', 'same_building']), ['next_building_id', 'next_building_name']].itertuples(index=False, name=None))
    issues: list[dict[str, str]] = []
    if current_pairs - allowed_pairs:
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.building_id', error_type='invalid_location_type', error_message='timeline 当前教学楼元数据无法在 teaching_building 映射中精确验证', action='stop_generation'))
    if next_pairs - allowed_pairs:
        issues.append(make_issue(stage='final_flow_tables', record_type='input_validation', source_id='timeline.next_building_id', error_type='invalid_location_type', error_message='timeline 下一教学楼元数据无法在 teaching_building 映射中精确验证', action='stop_generation'))
    return issues

def departure_validate_dormitory_locations(class_dorm_totals: pd.DataFrame, location_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验精确宿舍名称及以 D 开头的终点元数据。"""
    dorm_mapping = location_df.loc[location_df['location_type'].eq('dormitory'), ['raw_location', 'location_id', 'location_name']]
    mapping_names = set(dorm_mapping['raw_location'].tolist())
    issues: list[dict[str, str]] = []
    for dormitory in sorted(set(class_dorm_totals['dormitory_name'].tolist()) - mapping_names):
        issues.append(make_issue(stage='final_flow_tables', record_type='return_dormitory_split', source_id=str(dormitory), error_type='unmapped_dormitory', error_message=f'宿舍“{dormitory}”无法精确关联 dormitory 地点映射', action='stop_generation'))
    invalid_ids = dorm_mapping.loc[~dorm_mapping['location_id'].str.startswith('D'), 'raw_location']
    for dormitory in invalid_ids.tolist():
        issues.append(make_issue(stage='final_flow_tables', record_type='return_dormitory_split', source_id=str(dormitory), error_type='invalid_location_type', error_message=f'宿舍“{dormitory}”的 location_id 必须以 D 开头', action='stop_generation'))
    return issues

def departure_build_next_class_flows(timeline_df: pd.DataFrame) -> pd.DataFrame:
    """汇总前往其他教学楼连续课程的室外流向。"""
    rows = timeline_df.loc[timeline_df['movement_type'].eq('next_building')].copy()
    prepared = pd.DataFrame({'week': rows['week'], 'day_of_week': rows['day_of_week'], 'time': rows['end_time'], 'origin_id': rows['building_id'], 'origin_name': rows['building_name'], 'destination_id': rows['next_building_id'], 'destination_name': rows['next_building_name'], 'student_count': rows['student_count'], 'flow_type': 'next_class'}, columns=departure_FLOW_COLUMNS)
    flows = prepared.groupby(list(departure_FLOW_GROUP_COLUMNS), sort=False, dropna=False)['student_count'].sum().reset_index()
    flows['student_count'] = flows['student_count'].astype('int64')
    return flows.loc[:, list(departure_FLOW_COLUMNS)]

def departure_build_return_dormitory_flows(timeline_df: pd.DataFrame, class_dorm_totals: pd.DataFrame, location_df: pd.DataFrame) -> pd.DataFrame:
    """按班级实际宿舍人数展开每个返程事件。"""
    return_rows = timeline_df.loc[timeline_df['movement_type'].eq('return_dormitory'), ['week', 'day_of_week', 'end_time', 'building_id', 'building_name', 'class_name']]
    expanded = return_rows.merge(class_dorm_totals, on='class_name', how='left', sort=False, validate='many_to_many')
    dorm_mapping = location_df.loc[location_df['location_type'].eq('dormitory'), ['raw_location', 'location_id', 'location_name']].rename(columns={'location_id': 'destination_id', 'location_name': 'destination_name'})
    expanded = expanded.merge(dorm_mapping, left_on='dormitory_name', right_on='raw_location', how='left', sort=False, validate='many_to_one')
    prepared = pd.DataFrame({'week': expanded['week'], 'day_of_week': expanded['day_of_week'], 'time': expanded['end_time'], 'origin_id': expanded['building_id'], 'origin_name': expanded['building_name'], 'destination_id': expanded['destination_id'], 'destination_name': expanded['destination_name'], 'student_count': expanded['student_count'], 'flow_type': 'return_dormitory'}, columns=departure_FLOW_COLUMNS)
    flows = prepared.groupby(list(departure_FLOW_GROUP_COLUMNS), sort=False, dropna=False)['student_count'].sum().reset_index()
    flows['student_count'] = flows['student_count'].astype('int64')
    return flows.loc[:, list(departure_FLOW_COLUMNS)]

def departure_build_dormitory_departure_flows(dormitory_departures: pd.DataFrame, class_dorm_totals: pd.DataFrame, location_df: pd.DataFrame) -> pd.DataFrame:
    """按实际宿舍人数展开每门从宿舍出发的课程。"""
    expanded = dormitory_departures.loc[:, ['week', 'day_of_week', 'start_time', 'building_id', 'building_name', 'class_name']].merge(class_dorm_totals, on='class_name', how='left', sort=False, validate='many_to_many')
    dorm_mapping = location_df.loc[location_df['location_type'].eq('dormitory'), ['raw_location', 'location_id', 'location_name']].rename(columns={'location_id': 'origin_id', 'location_name': 'origin_name'})
    expanded = expanded.merge(dorm_mapping, left_on='dormitory_name', right_on='raw_location', how='left', sort=False, validate='many_to_one')
    prepared = pd.DataFrame({'week': expanded['week'], 'day_of_week': expanded['day_of_week'], 'time': expanded['start_time'].map(COURSE_START_TO_DORMITORY_DEPARTURE_TIME), 'origin_id': expanded['origin_id'], 'origin_name': expanded['origin_name'], 'destination_id': expanded['building_id'], 'destination_name': expanded['building_name'], 'student_count': expanded['student_count'], 'flow_type': 'from_dormitory'}, columns=departure_FLOW_COLUMNS)
    flows = prepared.groupby(list(departure_FLOW_GROUP_COLUMNS), sort=False, dropna=False)['student_count'].sum().reset_index()
    flows['student_count'] = flows['student_count'].astype('int64')
    return flows.loc[:, list(departure_FLOW_COLUMNS)]

def departure_build_dormitory_release_events(dormitory_departure_flows: pd.DataFrame) -> pd.DataFrame:
    """将宿舍出发人数汇总为宿舍释放事件。"""
    releases = dormitory_departure_flows.groupby(['week', 'day_of_week', 'time', 'origin_id', 'origin_name'], sort=False, dropna=False)['student_count'].sum().rename('released_count').reset_index().rename(columns={'origin_id': 'building_id', 'origin_name': 'building_name'})
    releases['exit_count'] = releases['released_count']
    releases[['released_count', 'exit_count']] = releases[['released_count', 'exit_count']].astype('int64')
    return releases.loc[:, list(departure_RELEASE_COLUMNS)]

def departure_combine_release_events(teaching_release_events: pd.DataFrame, dormitory_release_events: pd.DataFrame) -> pd.DataFrame:
    """合并教学楼和宿舍释放事件。"""
    return pd.concat([teaching_release_events, dormitory_release_events], ignore_index=True).sort_values(['week', 'day_of_week', 'time', 'building_id'], kind='mergesort', ignore_index=True)

def departure_combine_post_class_flows(next_class_flows: pd.DataFrame, return_dormitory_flows: pd.DataFrame, dormitory_departure_flows: pd.DataFrame) -> pd.DataFrame:
    """合并所有室外流向类型并稳定排序。"""
    combined = pd.concat([dormitory_departure_flows, next_class_flows, return_dormitory_flows], ignore_index=True).loc[:, list(departure_FLOW_COLUMNS)]
    flow_order = combined['flow_type'].map({'from_dormitory': 0, 'next_class': 1, 'return_dormitory': 2})
    return combined.assign(_flow_order=flow_order).sort_values(['week', 'day_of_week', 'time', 'origin_id', '_flow_order', 'destination_id'], kind='mergesort', ignore_index=True).drop(columns='_flow_order')

def departure_validate_release_events(timeline_df: pd.DataFrame, release_df: pd.DataFrame, dormitory_departure_flows: pd.DataFrame | None=None) -> list[dict[str, str]]:
    """校验释放事件主键、人数和同楼人数运算。"""
    issues: list[dict[str, str]] = []
    key = ['week', 'day_of_week', 'time', 'building_id']
    duplicate_key = release_df.duplicated(key, keep=False)
    if bool(duplicate_key.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='building_release_event', source_id='week|day_of_week|time|building_id', error_type='duplicate_output_key', error_message=f'释放事件表存在 {int(duplicate_key.sum())} 条重复主键记录', action='stop_generation'))
    counts_valid = is_integer_dtype(release_df['released_count'].dtype) and is_integer_dtype(release_df['exit_count'].dtype) and bool(release_df['released_count'].gt(0).all()) and bool(release_df['exit_count'].ge(0).all()) and bool(release_df['released_count'].ge(release_df['exit_count']).all())
    if not counts_valid:
        issues.append(make_issue(stage='final_flow_tables', record_type='building_release_event', source_id='', error_type='release_count_mismatch', error_message='释放事件人数必须满足 released_count >= exit_count >= 0', action='stop_generation'))
    teaching_expected = departure_build_building_release_events(timeline_df)
    if dormitory_departure_flows is None:
        expected = release_df
        teaching_actual = release_df.loc[release_df['building_id'].str.startswith('T')].reset_index(drop=True)
        if not teaching_actual.equals(teaching_expected):
            issues.append(make_issue(stage='final_flow_tables', record_type='building_release_event', source_id='', error_type='release_count_mismatch', error_message='教学楼释放事件与 timeline 动态重算结果不一致', action='stop_generation'))
    else:
        expected = departure_combine_release_events(teaching_expected, departure_build_dormitory_release_events(dormitory_departure_flows))
    compare_columns = list(departure_RELEASE_COLUMNS)
    if not release_df.loc[:, compare_columns].equals(expected.loc[:, compare_columns]):
        issues.append(make_issue(stage='final_flow_tables', record_type='building_release_event', source_id='', error_type='release_count_mismatch', error_message='释放事件表与 timeline 动态重算结果不一致', action='stop_generation'))
    same_counts = timeline_df.loc[timeline_df['movement_type'].eq('same_building')].groupby(list(departure_RELEASE_GROUP_COLUMNS), sort=False, dropna=False)['student_count'].sum().rename('same_count').reset_index().rename(columns={'end_time': 'time'})
    check = release_df.merge(same_counts, on=['week', 'day_of_week', 'time', 'building_id', 'building_name'], how='left', validate='one_to_one')
    check['same_count'] = check['same_count'].fillna(0).astype('int64')
    if not bool((check['released_count'] - check['exit_count']).eq(check['same_count']).all()):
        issues.append(make_issue(stage='final_flow_tables', record_type='building_release_event', source_id='', error_type='exit_count_mismatch', error_message='released_count - exit_count 与 same_building 人数不一致', action='stop_generation'))
    departure_total = int(release_df.loc[release_df['building_id'].str.startswith('D'), 'released_count'].sum()) if dormitory_departure_flows is None else int(dormitory_departure_flows['student_count'].sum())
    expected_release_total = int(timeline_df['student_count'].sum()) + departure_total
    if int(release_df['released_count'].sum()) != expected_release_total:
        issues.append(make_issue(stage='final_flow_tables', record_type='building_release_event', source_id='', error_type='release_count_mismatch', error_message='全部 released_count 与 timeline 总人数不一致', action='stop_generation'))
    forced_exit = release_df['time'].isin(['11:50', '18:20'])
    if not bool(release_df.loc[forced_exit, 'released_count'].eq(release_df.loc[forced_exit, 'exit_count']).all()):
        issues.append(make_issue(stage='final_flow_tables', record_type='building_release_event', source_id='release.time', error_type='exit_count_mismatch', error_message='11:50 和 18:20 的释放事件必须全部离开教学楼', action='stop_generation'))
    return issues

def departure_validate_post_class_flows(flow_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验最终流向的主键、人数、允许类型和终点类型。"""
    issues: list[dict[str, str]] = []
    key = ['week', 'day_of_week', 'time', 'origin_id', 'destination_id', 'flow_type']
    duplicate_key = flow_df.duplicated(key, keep=False)
    if bool(duplicate_key.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='post_class_flow', source_id='week|day_of_week|time|origin_id|destination_id|flow_type', error_type='duplicate_output_key', error_message=f'流向表存在 {int(duplicate_key.sum())} 条重复主键记录', action='stop_generation'))
    if not is_integer_dtype(flow_df['student_count'].dtype) or flow_df['student_count'].isna().any() or (not bool(flow_df['student_count'].gt(0).all())):
        issues.append(make_issue(stage='final_flow_tables', record_type='post_class_flow', source_id='', error_type='invalid_student_count', error_message='流向表 student_count 必须全部为正整数', action='stop_generation'))
    if not set(flow_df['flow_type']).issubset(departure_ALLOWED_FLOW_TYPES):
        issues.append(make_issue(stage='final_flow_tables', record_type='post_class_flow', source_id='flow_type', error_type='invalid_movement_type', error_message='流向表只能包含 from_dormitory、next_class 和 return_dormitory', action='stop_generation'))
    next_rows = flow_df['flow_type'].eq('next_class')
    return_rows = flow_df['flow_type'].eq('return_dormitory')
    departure_rows = flow_df['flow_type'].eq('from_dormitory')
    invalid_next = next_rows & (~flow_df['origin_id'].str.startswith('T') | ~flow_df['destination_id'].str.startswith('T'))
    invalid_return = return_rows & (~flow_df['origin_id'].str.startswith('T') | ~flow_df['destination_id'].str.startswith('D'))
    invalid_departure = departure_rows & (~flow_df['origin_id'].str.startswith('D') | ~flow_df['destination_id'].str.startswith('T'))
    same_next = flow_df['flow_type'].eq('next_class') & flow_df['origin_id'].eq(flow_df['destination_id'])
    if bool((invalid_next | invalid_return | invalid_departure | same_next).any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='post_class_flow', source_id='', error_type='invalid_flow_destination', error_message='流向表包含不符合双向 T/D 地点约束的记录', action='stop_generation'))
    invalid_next_time = next_rows & ~flow_df['time'].isin(DIRECT_END_TO_START_TIME)
    if bool(invalid_next_time.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='post_class_flow', source_id='post_class_flows.time', error_type='invalid_period_transition', error_message='next_class 须在同阶段相邻节次之间发生', action='stop_generation'))
    invalid_departure_time = departure_rows & ~flow_df['time'].isin(COURSE_START_TO_DORMITORY_DEPARTURE_TIME.values())
    if bool(invalid_departure_time.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='post_class_flow', source_id='post_class_flows.time', error_type='invalid_course_time', error_message='宿舍出发流向必须记录为对应课程开始前30分钟', action='stop_generation'))
    return issues

def departure_validate_event_flow_conservation(timeline_df: pd.DataFrame, release_df: pd.DataFrame, flow_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验事件级、全局及流向分类的人数守恒。"""
    issues: list[dict[str, str]] = []
    event_key = ['week', 'day_of_week', 'time', 'origin_id']
    expected = release_df.rename(columns={'building_id': 'origin_id'}).loc[:, [*event_key, 'exit_count']]
    actual = flow_df.groupby(event_key, sort=False, dropna=False)['student_count'].sum().rename('flow_count').reset_index()
    event_check = expected.merge(actual, on=event_key, how='outer', validate='one_to_one')
    event_check['exit_count'] = event_check['exit_count'].fillna(-1).astype('int64')
    event_check['flow_count'] = event_check['flow_count'].fillna(0).astype('int64')
    mismatches = event_check['exit_count'].ne(event_check['flow_count'])
    if bool(mismatches.any()):
        issues.append(make_issue(stage='final_flow_tables', record_type='post_class_flow', source_id='week|day_of_week|time|origin_id', error_type='event_flow_count_mismatch', error_message=f'存在 {int(mismatches.sum())} 个教学楼事件的 exit_count 与流向人数不一致', action='stop_generation'))
    exit_total = int(release_df['exit_count'].sum())
    flow_total = int(flow_df['student_count'].sum())
    if exit_total != flow_total:
        issues.append(make_issue(stage='final_flow_tables', record_type='post_class_flow', source_id='', error_type='global_flow_count_mismatch', error_message=f'全局离楼人数 {exit_total} 与流向人数 {flow_total} 不一致', action='stop_generation'))
    next_expected = int(timeline_df.loc[timeline_df['movement_type'].eq('next_building'), 'student_count'].sum())
    return_expected = int(timeline_df.loc[timeline_df['movement_type'].eq('return_dormitory'), 'student_count'].sum())
    next_actual = int(flow_df.loc[flow_df['flow_type'].eq('next_class'), 'student_count'].sum())
    return_actual = int(flow_df.loc[flow_df['flow_type'].eq('return_dormitory'), 'student_count'].sum())
    departure_expected = int(departure_identify_courses_departing_from_dormitory(timeline_df)['student_count'].sum())
    departure_actual = int(flow_df.loc[flow_df['flow_type'].eq('from_dormitory'), 'student_count'].sum())
    if next_expected != next_actual or return_expected != return_actual or departure_expected != departure_actual:
        issues.append(make_issue(stage='final_flow_tables', record_type='post_class_flow', source_id='', error_type='global_flow_count_mismatch', error_message='三类双向流向人数与 timeline/宿舍出发课程不一致', action='stop_generation'))
    if exit_total != departure_actual + next_actual + return_actual:
        issues.append(make_issue(stage='final_flow_tables', record_type='post_class_flow', source_id='', error_type='global_flow_count_mismatch', error_message='全部 exit_count 不等于三类双向室外流向人数之和', action='stop_generation'))
    return issues
arrival_START_TO_PREVIOUS_END_TIME = DIRECT_START_TO_PREVIOUS_END_TIME
arrival_TIMELINE_REQUIRED_COLUMNS = ('week', 'day_of_week', 'session_id', 'class_name', 'student_count', 'start_slot', 'end_slot', 'start_time', 'end_time', 'building_id', 'building_name', 'movement_type')
arrival_DORM_REQUIRED_COLUMNS = ('class_name', 'dormitory_name', 'student_count')
arrival_LOCATION_REQUIRED_COLUMNS = ('raw_location', 'location_id', 'location_name', 'location_type')
arrival_RELEASE_REQUIRED_COLUMNS = ('week', 'day_of_week', 'time', 'building_id', 'building_name', 'released_count', 'exit_count')
arrival_POST_FLOW_REQUIRED_COLUMNS = ('week', 'day_of_week', 'time', 'origin_id', 'origin_name', 'destination_id', 'destination_name', 'student_count', 'flow_type')
arrival_ENTRY_EVENT_COLUMNS = ('week', 'day_of_week', 'time', 'building_id', 'building_name', 'class_attendance_count', 'continuing_inside_count', 'entry_count', 'from_other_buildings_count', 'from_dormitories_count')
arrival_PRE_FLOW_COLUMNS = ('week', 'day_of_week', 'time', 'origin_id', 'origin_name', 'destination_id', 'destination_name', 'student_count', 'flow_type')
arrival_ALLOWED_LOCATION_TYPES = frozenset({'teaching_building', 'dormitory'})
arrival_ALLOWED_POST_FLOW_TYPES = frozenset({'from_dormitory', 'next_class', 'return_dormitory'})
arrival_ALLOWED_ENTRY_TYPES = frozenset({'continuing_inside', 'from_other_building', 'from_dormitory'})
arrival_ALLOWED_PRE_FLOW_TYPES = frozenset({'from_other_building', 'from_dormitory', 'return_dormitory'})
arrival_ENTRY_EVENT_GROUP_COLUMNS = ('week', 'day_of_week', 'start_time', 'building_id', 'building_name')
arrival_PRE_FLOW_GROUP_COLUMNS = ('week', 'day_of_week', 'time', 'origin_id', 'origin_name', 'destination_id', 'destination_name', 'flow_type')

def arrival_validate_input_schemas(timeline_df: pd.DataFrame, dorm_df: pd.DataFrame, location_df: pd.DataFrame, release_df: pd.DataFrame, post_flow_df: pd.DataFrame) -> list[dict[str, str]]:
    """在处理字段值前校验所有必需字段。"""
    issues: list[dict[str, str]] = []
    sources = (('timeline', timeline_df, arrival_TIMELINE_REQUIRED_COLUMNS), ('dorm_distribution', dorm_df, arrival_DORM_REQUIRED_COLUMNS), ('location_mapping', location_df, arrival_LOCATION_REQUIRED_COLUMNS), ('building_release_events', release_df, arrival_RELEASE_REQUIRED_COLUMNS), ('post_class_flows', post_flow_df, arrival_POST_FLOW_REQUIRED_COLUMNS))
    for source_name, frame, required_columns in sources:
        for column in required_columns:
            if column not in frame.columns:
                issues.append(make_issue(stage='building_entry_generation', record_type='input_validation', source_id=f'{source_name}.{column}', error_type='missing_required_column', error_message=f'{source_name} 缺少必要字段：{column}', action='stop_generation'))
    return issues

def arrival__invalid_integer_mask(series: pd.Series, *, allow_zero: bool=False) -> pd.Series:
    """返回空值、非有限值、非整数或超出范围的记录。"""
    numeric = pd.to_numeric(series, errors='coerce')
    finite = numeric.map(lambda value: math.isfinite(value) if pd.notna(value) else False)
    lower_invalid = numeric.lt(0) if allow_zero else numeric.le(0)
    return numeric.isna() | ~finite | lower_invalid | numeric.mod(1).ne(0)

def arrival__missing_value_issues(frame: pd.DataFrame, columns: Sequence[str], source_name: str) -> list[dict[str, str]]:
    """报告必需字段中的真实空值，不修改原值。"""
    issues: list[dict[str, str]] = []
    for column in columns:
        count = int(frame[column].isna().sum())
        if count:
            issues.append(make_issue(stage='building_entry_generation', record_type='input_validation', source_id=f'{source_name}.{column}', error_type='missing_required_value', error_message=f'{source_name}.{column} 存在 {count} 条空值', action='stop_generation'))
    return issues

def arrival__metadata_conflict(frame: pd.DataFrame, id_column: str, name_column: str) -> bool:
    """判断一个标识符是否对应多个名称。"""
    counts = frame.groupby(id_column, dropna=False)[name_column].nunique(dropna=False)
    return bool(counts.gt(1).any())

def arrival_validate_timeline_keys(timeline_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验时间线主键、时间字段、人数和教学楼元数据。"""
    issues = arrival__missing_value_issues(timeline_df, arrival_TIMELINE_REQUIRED_COLUMNS, 'timeline')
    invalid_counts = arrival__invalid_integer_mask(timeline_df['student_count'])
    if bool(invalid_counts.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='course_entry', source_id='timeline.student_count', error_type='invalid_student_count', error_message=f'timeline 存在 {int(invalid_counts.sum())} 条无效 student_count', action='stop_generation'))
    for column in ('week', 'day_of_week', 'start_slot', 'end_slot'):
        invalid = arrival__invalid_integer_mask(timeline_df[column])
        if bool(invalid.any()):
            issues.append(make_issue(stage='building_entry_generation', record_type='course_entry', source_id=f'timeline.{column}', error_type='invalid_course_time', error_message=f'timeline.{column} 存在 {int(invalid.sum())} 条无效整数', action='stop_generation'))
    numeric_start = pd.to_numeric(timeline_df['start_slot'], errors='coerce')
    numeric_end = pd.to_numeric(timeline_df['end_slot'], errors='coerce')
    invalid_start = ~numeric_start.isin(arrival_START_TIME_MAP)
    invalid_end = ~numeric_end.isin(arrival_END_TIME_MAP)
    invalid_pair = numeric_end.lt(numeric_start) | numeric_start.map(PERIOD_BY_START_SLOT).ne(numeric_end.map(PERIOD_BY_START_SLOT))
    if bool((invalid_start | invalid_end | invalid_pair).any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='course_entry', source_id='timeline.start_slot|end_slot', error_type='invalid_course_time', error_message='timeline 包含非法开始/结束节次组合', action='stop_generation'))
    expected_start_time = numeric_start.map(arrival_START_TIME_MAP)
    expected_end_time = numeric_end.map(arrival_END_TIME_MAP)
    invalid_time_map = timeline_df['start_time'].ne(expected_start_time) | timeline_df['end_time'].ne(expected_end_time)
    if bool(invalid_time_map.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='course_entry', source_id='timeline.start_time|end_time', error_type='invalid_course_time', error_message='timeline 的节次与 start_time/end_time 固定映射不一致', action='stop_generation'))
    key = ['class_name', 'week', 'day_of_week', 'start_slot']
    duplicate_key = timeline_df.duplicated(key, keep=False)
    if bool(duplicate_key.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='course_entry', source_id='class_name|week|day_of_week|start_slot', error_type='duplicate_course_key', error_message=f'timeline 存在 {int(duplicate_key.sum())} 条重复班级课程主键', action='stop_generation'))
    previous_key = ['class_name', 'week', 'day_of_week', 'end_slot']
    duplicate_previous = timeline_df.duplicated(previous_key, keep=False)
    if bool(duplicate_previous.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='course_entry', source_id='class_name|week|day_of_week|end_slot', error_type='multiple_previous_courses', error_message=f'timeline 存在可使当前课程关联多个连续上一课程的 {int(duplicate_previous.sum())} 条候选记录', action='stop_generation'))
    invalid_origins = ~timeline_df['building_id'].fillna('').str.startswith('T')
    if bool(invalid_origins.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='course_entry', source_id='timeline.building_id', error_type='invalid_location_type', error_message=f'timeline 存在 {int(invalid_origins.sum())} 条非教学楼地点', action='stop_generation'))
    if arrival__metadata_conflict(timeline_df, 'building_id', 'building_name'):
        issues.append(make_issue(stage='building_entry_generation', record_type='course_entry', source_id='timeline.building_id', error_type='location_metadata_mismatch', error_message='timeline 中同一 building_id 对应多个 building_name', action='stop_generation'))
    return issues

def arrival_validate_dorm_distribution(dorm_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验宿舍主键和正整数人数。"""
    issues = arrival__missing_value_issues(dorm_df, arrival_DORM_REQUIRED_COLUMNS, 'dorm_distribution')
    invalid_counts = arrival__invalid_integer_mask(dorm_df['student_count'])
    if bool(invalid_counts.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='dormitory_split', source_id='dorm_distribution.student_count', error_type='invalid_student_count', error_message=f'宿舍分布存在 {int(invalid_counts.sum())} 条无效 student_count', action='stop_generation'))
    return issues

def arrival_validate_location_mapping(location_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验原始地点主键和稳定的地点元数据。"""
    issues = arrival__missing_value_issues(location_df, arrival_LOCATION_REQUIRED_COLUMNS, 'location_mapping')
    duplicate_raw = location_df['raw_location'].duplicated(keep=False)
    if bool(duplicate_raw.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='input_validation', source_id='location_mapping.raw_location', error_type='duplicate_output_key', error_message=f'地点映射存在 {int(duplicate_raw.sum())} 条重复 raw_location', action='stop_generation'))
    unknown_types = sorted(set(location_df['location_type'].dropna()) - arrival_ALLOWED_LOCATION_TYPES)
    if unknown_types:
        issues.append(make_issue(stage='building_entry_generation', record_type='input_validation', source_id='location_mapping.location_type', error_type='invalid_location_type', error_message='地点映射包含未知类型：' + ', '.join(unknown_types), action='stop_generation'))
    metadata = location_df.loc[:, ['location_id', 'location_name', 'location_type']].drop_duplicates().groupby('location_id', dropna=False).size()
    if bool(metadata.gt(1).any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='input_validation', source_id='location_mapping.location_id', error_type='location_metadata_mismatch', error_message='同一 location_id 对应多个名称或地点类型', action='stop_generation'))
    invalid_teaching = location_df['location_type'].eq('teaching_building') & ~location_df['location_id'].fillna('').str.startswith('T')
    invalid_dormitory = location_df['location_type'].eq('dormitory') & ~location_df['location_id'].fillna('').str.startswith('D')
    if bool((invalid_teaching | invalid_dormitory).any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='input_validation', source_id='location_mapping.location_id', error_type='invalid_location_type', error_message='地点映射的 location_id 前缀与 location_type 不一致', action='stop_generation'))
    return issues

def arrival_validate_release_events(release_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验已有释放事件的主键、人数和教学楼元数据。"""
    issues = arrival__missing_value_issues(release_df, arrival_RELEASE_REQUIRED_COLUMNS, 'building_release_events')
    invalid_released = arrival__invalid_integer_mask(release_df['released_count'])
    invalid_exit = arrival__invalid_integer_mask(release_df['exit_count'], allow_zero=True)
    if bool((invalid_released | invalid_exit).any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='building_release_events.counts', error_type='invalid_student_count', error_message='释放事件表包含无效 released_count 或 exit_count', action='stop_generation'))
    released_numeric = pd.to_numeric(release_df['released_count'], errors='coerce')
    exit_numeric = pd.to_numeric(release_df['exit_count'], errors='coerce')
    if bool(released_numeric.lt(exit_numeric).any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='', error_type='release_attendance_mismatch', error_message='释放事件表存在 released_count 小于 exit_count 的记录', action='stop_generation'))
    key = ['week', 'day_of_week', 'time', 'building_id']
    duplicate_key = release_df.duplicated(key, keep=False)
    if bool(duplicate_key.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='week|day_of_week|time|building_id', error_type='duplicate_output_key', error_message=f'释放事件表存在 {int(duplicate_key.sum())} 条重复事件键', action='stop_generation'))
    invalid_ids = ~release_df['building_id'].fillna('').str.startswith(('T', 'D'))
    if bool(invalid_ids.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='building_release_events.building_id', error_type='invalid_location_type', error_message='释放事件表的 building_id 必须以 T 或 D 开头', action='stop_generation'))
    if arrival__metadata_conflict(release_df, 'building_id', 'building_name'):
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='building_release_events.building_id', error_type='location_metadata_mismatch', error_message='释放事件表中同一 building_id 对应多个名称', action='stop_generation'))
    return issues

def arrival_validate_post_class_flows(post_flow_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验已有课后流向的主键、人数和地点类型。"""
    issues = arrival__missing_value_issues(post_flow_df, arrival_POST_FLOW_REQUIRED_COLUMNS, 'post_class_flows')
    invalid_counts = arrival__invalid_integer_mask(post_flow_df['student_count'])
    if bool(invalid_counts.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='post_class_flows.student_count', error_type='invalid_student_count', error_message=f'课后流向表存在 {int(invalid_counts.sum())} 条无效 student_count', action='stop_generation'))
    unknown_types = sorted(set(post_flow_df['flow_type'].dropna()) - arrival_ALLOWED_POST_FLOW_TYPES)
    if unknown_types:
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='post_class_flows.flow_type', error_type='invalid_flow_type', error_message='课后流向表包含未知 flow_type：' + ', '.join(unknown_types), action='stop_generation'))
    key = ['week', 'day_of_week', 'time', 'origin_id', 'destination_id', 'flow_type']
    duplicate_key = post_flow_df.duplicated(key, keep=False)
    if bool(duplicate_key.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='week|day_of_week|time|origin_id|destination_id|flow_type', error_type='duplicate_output_key', error_message=f'课后流向表存在 {int(duplicate_key.sum())} 条重复流向键', action='stop_generation'))
    next_rows = post_flow_df['flow_type'].eq('next_class')
    return_rows = post_flow_df['flow_type'].eq('return_dormitory')
    departure_rows = post_flow_df['flow_type'].eq('from_dormitory')
    invalid_next = next_rows & (~post_flow_df['origin_id'].fillna('').str.startswith('T') | ~post_flow_df['destination_id'].fillna('').str.startswith('T') | post_flow_df['origin_id'].eq(post_flow_df['destination_id']))
    invalid_return = return_rows & (~post_flow_df['origin_id'].fillna('').str.startswith('T') | ~post_flow_df['destination_id'].fillna('').str.startswith('D'))
    invalid_departure = departure_rows & (~post_flow_df['origin_id'].fillna('').str.startswith('D') | ~post_flow_df['destination_id'].fillna('').str.startswith('T'))
    if bool((invalid_next | invalid_return | invalid_departure).any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='post_class_flows.location_ids', error_type='invalid_location_type', error_message='课后流向表包含不符合教学楼/宿舍类型约束的流向', action='stop_generation'))
    invalid_departure_time = departure_rows & ~post_flow_df['time'].isin(COURSE_START_TO_DORMITORY_DEPARTURE_TIME.values())
    if bool(invalid_departure_time.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='post_class_flows.time', error_type='invalid_course_time', error_message='课后表中的宿舍出发流向必须记录为课程开始前30分钟', action='stop_generation'))
    return issues

def arrival_validate_locations_against_mapping(timeline_df: pd.DataFrame, release_df: pd.DataFrame, post_flow_df: pd.DataFrame, location_df: pd.DataFrame) -> list[dict[str, str]]:
    """对照映射表交叉校验所有输入地点 ID 和名称。"""
    teaching = location_df.loc[location_df['location_type'].eq('teaching_building'), ['location_id', 'location_name']].drop_duplicates()
    dormitories = location_df.loc[location_df['location_type'].eq('dormitory'), ['location_id', 'location_name']].drop_duplicates()
    teaching_pairs = set(teaching.itertuples(index=False, name=None))
    dormitory_pairs = set(dormitories.itertuples(index=False, name=None))
    pairs_to_check = [('timeline.building', set(timeline_df[['building_id', 'building_name']].itertuples(index=False, name=None)), teaching_pairs), ('release.teaching_building', set(release_df.loc[release_df['building_id'].str.startswith('T'), ['building_id', 'building_name']].itertuples(index=False, name=None)), teaching_pairs), ('release.dormitory', set(release_df.loc[release_df['building_id'].str.startswith('D'), ['building_id', 'building_name']].itertuples(index=False, name=None)), dormitory_pairs)]
    post_next = post_flow_df['flow_type'].eq('next_class')
    post_return = post_flow_df['flow_type'].eq('return_dormitory')
    post_departure = post_flow_df['flow_type'].eq('from_dormitory')
    pairs_to_check.extend([('post.teaching_origin', set(post_flow_df.loc[post_next | post_return, ['origin_id', 'origin_name']].itertuples(index=False, name=None)), teaching_pairs), ('post.dormitory_origin', set(post_flow_df.loc[post_departure, ['origin_id', 'origin_name']].itertuples(index=False, name=None)), dormitory_pairs), ('post.next_destination', set(post_flow_df.loc[post_next, ['destination_id', 'destination_name']].itertuples(index=False, name=None)), teaching_pairs), ('post.dorm_destination', set(post_flow_df.loc[post_return, ['destination_id', 'destination_name']].itertuples(index=False, name=None)), dormitory_pairs), ('post.departure_destination', set(post_flow_df.loc[post_departure, ['destination_id', 'destination_name']].itertuples(index=False, name=None)), teaching_pairs)])
    issues: list[dict[str, str]] = []
    for source_id, actual_pairs, allowed_pairs in pairs_to_check:
        if actual_pairs - allowed_pairs:
            issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id=source_id, error_type='location_metadata_mismatch', error_message=f'{source_id} 的地点 ID/名称无法在地点映射中精确验证', action='stop_generation'))
    return issues

def arrival_prepare_numeric_inputs(timeline_df: pd.DataFrame, dorm_df: pd.DataFrame, release_df: pd.DataFrame, post_flow_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    timeline, dorm = departure_prepare_numeric_inputs(timeline_df, dorm_df)
    release, post_flow = (release_df.copy(), post_flow_df.copy())
    for column in ('week', 'day_of_week', 'released_count', 'exit_count'):
        release[column] = pd.to_numeric(release[column], errors='raise').astype('int64')
    for column in ('week', 'day_of_week', 'student_count'):
        post_flow[column] = pd.to_numeric(post_flow[column], errors='raise').astype('int64')
    return (timeline, dorm, release, post_flow)

def arrival_map_dormitory_locations(class_dorm_totals: pd.DataFrame, location_df: pd.DataFrame) -> tuple[pd.DataFrame, list[dict[str, str]]]:
    """将每个宿舍名称精确映射到以 D 开头的标准地点。"""
    dorm_mapping = location_df.loc[location_df['location_type'].eq('dormitory'), ['raw_location', 'location_id', 'location_name']]
    mapped = class_dorm_totals.merge(dorm_mapping, left_on='dormitory_name', right_on='raw_location', how='left', sort=False, validate='many_to_one')
    issues: list[dict[str, str]] = []
    missing = mapped['location_id'].isna()
    for dormitory in sorted(set(mapped.loc[missing, 'dormitory_name'].tolist())):
        issues.append(make_issue(stage='building_entry_generation', record_type='dormitory_split', source_id=str(dormitory), error_type='unmapped_dormitory', error_message=f'宿舍“{dormitory}”无法精确关联地点映射', action='stop_generation'))
    has_location_id = mapped['location_id'].notna()
    is_dormitory_id = mapped['location_id'].astype('string').str.startswith('D', na=False)
    invalid_type = has_location_id & ~is_dormitory_id
    for dormitory in sorted(set(mapped.loc[invalid_type, 'dormitory_name'].tolist())):
        issues.append(make_issue(stage='building_entry_generation', record_type='dormitory_split', source_id=str(dormitory), error_type='invalid_location_type', error_message=f'宿舍“{dormitory}”的地点 ID 不是 D 类型', action='stop_generation'))
    return (mapped, issues)

def arrival_identify_previous_consecutive_courses(timeline_df: pd.DataFrame) -> pd.DataFrame:
    """仅关联符合共用时段规则的前一门课程。"""
    current = timeline_df.copy()
    current['_source_row'] = range(len(current))
    current['previous_end_slot'] = current['start_slot'].map(DIRECT_PREVIOUS_END_BY_START)
    previous = timeline_df.loc[:, ['class_name', 'week', 'day_of_week', 'end_slot', 'session_id', 'building_id', 'building_name', 'end_time']].rename(columns={'end_slot': 'previous_end_slot', 'session_id': 'previous_session_id', 'building_id': 'previous_building_id', 'building_name': 'previous_building_name', 'end_time': 'previous_end_time'})
    joined = current.merge(previous, on=['class_name', 'week', 'day_of_week', 'previous_end_slot'], how='left', sort=False, validate='many_to_one')
    return joined.sort_values('_source_row', kind='mergesort').drop(columns='_source_row').reset_index(drop=True)

def arrival_classify_course_entries(course_entries: pd.DataFrame) -> pd.DataFrame:
    """根据前一门连续课程独立分类每门课程。"""
    result = course_entries.copy()
    has_previous = result['previous_session_id'].notna()
    same_building = has_previous & result['previous_building_id'].eq(result['building_id'])
    other_building = has_previous & result['previous_building_id'].ne(result['building_id'])
    result['entry_source_type'] = 'from_dormitory'
    result.loc[same_building, 'entry_source_type'] = 'continuing_inside'
    result.loc[other_building, 'entry_source_type'] = 'from_other_building'
    return result

def arrival_validate_class_level_conservation(course_entries: pd.DataFrame, mapped_class_dorm_totals: pd.DataFrame) -> list[dict[str, str]]:
    """校验宿舍分配和跨教学楼班级流向人数。"""
    issues: list[dict[str, str]] = []
    period_starts = course_entries['start_slot'].isin(PERIOD_START_SLOTS)
    invalid_period_start = period_starts & ~course_entries['entry_source_type'].eq('from_dormitory')
    direct_entry = course_entries['entry_source_type'].isin(['continuing_inside', 'from_other_building'])
    invalid_direct_entry = direct_entry & ~course_entries['start_slot'].isin(DIRECT_PREVIOUS_END_BY_START)
    has_previous = course_entries['previous_session_id'].notna()
    transition_pairs = pd.Series(list(zip(course_entries['previous_end_slot'], course_entries['start_slot'], strict=True)), index=course_entries.index)
    invalid_transition = has_previous & ~transition_pairs.isin(DIRECT_TRANSITIONS)
    if bool((invalid_period_start | invalid_direct_entry | invalid_transition).any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='course_entry', source_id='timeline.start_slot', error_type='invalid_period_transition', error_message='课程进入来源违反阶段规则：1、5、9 节必须从宿舍进入，仅相邻节次允许关联上一教学楼', action='stop_generation'))
    dorm_totals = mapped_class_dorm_totals.groupby('class_name', sort=False)['student_count'].sum()
    dorm_entries = course_entries.loc[course_entries['entry_source_type'].eq('from_dormitory'), ['week', 'day_of_week', 'session_id', 'class_name', 'student_count']].copy()
    expected = dorm_entries['class_name'].map(dorm_totals)
    missing_classes = sorted(set(dorm_entries.loc[expected.isna(), 'class_name'].tolist()))
    for class_name in missing_classes:
        issues.append(make_issue(stage='building_entry_generation', record_type='dormitory_split', source_id=str(class_name), error_type='unmatched_class_dorm_distribution', error_message=f'班级“{class_name}”无法关联宿舍人数分布', action='stop_generation'))
    mismatches = expected.notna() & expected.ne(dorm_entries['student_count'])
    mismatch_rows = dorm_entries.loc[mismatches]
    for row in mismatch_rows.itertuples(index=False):
        source_id = f'{row.week}|{row.day_of_week}|{row.session_id}|{row.class_name}'
        issues.append(make_issue(stage='building_entry_generation', record_type='dormitory_split', source_id=source_id, error_type='class_dorm_count_mismatch', error_message=f'班级“{row.class_name}”的 timeline 人数与宿舍人数合计不一致', action='stop_generation'))
    other_entries = course_entries.loc[course_entries['entry_source_type'].eq('from_other_building')]
    invalid_other = other_entries['previous_building_id'].isna() | other_entries['previous_building_name'].isna() | other_entries['previous_building_id'].eq(other_entries['building_id'])
    if bool(invalid_other.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='course_entry', source_id='from_other_building', error_type='entry_event_count_mismatch', error_message='跨楼进入课程缺少有效且不同的上一教学楼', action='stop_generation'))
    return issues

def arrival_build_building_entry_events(course_entries: pd.DataFrame) -> pd.DataFrame:
    """汇总班级到课、楼内续课和室外进入人数。"""
    prepared = course_entries.loc[:, [*arrival_ENTRY_EVENT_GROUP_COLUMNS, 'student_count', 'entry_source_type']].copy()
    prepared['_continuing'] = prepared['student_count'].where(prepared['entry_source_type'].eq('continuing_inside'), 0)
    prepared['_from_other'] = prepared['student_count'].where(prepared['entry_source_type'].eq('from_other_building'), 0)
    prepared['_from_dormitory'] = prepared['student_count'].where(prepared['entry_source_type'].eq('from_dormitory'), 0)
    events = prepared.groupby(list(arrival_ENTRY_EVENT_GROUP_COLUMNS), sort=False, dropna=False).agg(class_attendance_count=('student_count', 'sum'), continuing_inside_count=('_continuing', 'sum'), from_other_buildings_count=('_from_other', 'sum'), from_dormitories_count=('_from_dormitory', 'sum')).reset_index().rename(columns={'start_time': 'time'})
    events['entry_count'] = events['from_other_buildings_count'] + events['from_dormitories_count']
    count_columns = ['class_attendance_count', 'continuing_inside_count', 'entry_count', 'from_other_buildings_count', 'from_dormitories_count']
    events[count_columns] = events[count_columns].astype('int64')
    return events.loc[:, list(arrival_ENTRY_EVENT_COLUMNS)].sort_values(['week', 'day_of_week', 'time', 'building_id'], kind='mergesort', ignore_index=True)

def arrival_build_other_building_entry_flows(course_entries: pd.DataFrame) -> pd.DataFrame:
    """汇总教学楼间紧邻课程的流向。"""
    rows = course_entries.loc[course_entries['entry_source_type'].eq('from_other_building')]
    prepared = pd.DataFrame({'week': rows['week'], 'day_of_week': rows['day_of_week'], 'time': rows['start_time'], 'origin_id': rows['previous_building_id'], 'origin_name': rows['previous_building_name'], 'destination_id': rows['building_id'], 'destination_name': rows['building_name'], 'student_count': rows['student_count'], 'flow_type': 'from_other_building'}, columns=arrival_PRE_FLOW_COLUMNS)
    flows = prepared.groupby(list(arrival_PRE_FLOW_GROUP_COLUMNS), sort=False, dropna=False)['student_count'].sum().reset_index()
    flows['student_count'] = flows['student_count'].astype('int64')
    return flows.loc[:, list(arrival_PRE_FLOW_COLUMNS)]

def arrival_build_dormitory_entry_flows(course_entries: pd.DataFrame, mapped_class_dorm_totals: pd.DataFrame) -> pd.DataFrame:
    """按班级真实宿舍分布展开每门从宿舍出发的课程。"""
    rows = course_entries.loc[course_entries['entry_source_type'].eq('from_dormitory'), ['week', 'day_of_week', 'start_time', 'building_id', 'building_name', 'class_name']]
    expanded = rows.merge(mapped_class_dorm_totals, on='class_name', how='left', sort=False, validate='many_to_many')
    prepared = pd.DataFrame({'week': expanded['week'], 'day_of_week': expanded['day_of_week'], 'time': expanded['start_time'], 'origin_id': expanded['location_id'], 'origin_name': expanded['location_name'], 'destination_id': expanded['building_id'], 'destination_name': expanded['building_name'], 'student_count': expanded['student_count'], 'flow_type': 'from_dormitory'}, columns=arrival_PRE_FLOW_COLUMNS)
    flows = prepared.groupby(list(arrival_PRE_FLOW_GROUP_COLUMNS), sort=False, dropna=False)['student_count'].sum().reset_index()
    flows['student_count'] = flows['student_count'].astype('int64')
    return flows.loc[:, list(arrival_PRE_FLOW_COLUMNS)]

def arrival_build_return_dormitory_entry_flows(course_entries: pd.DataFrame, mapped_class_dorm_totals: pd.DataFrame) -> pd.DataFrame:
    """将每门课程的返程展开为教学楼到宿舍流向。"""
    rows = course_entries.loc[course_entries['movement_type'].eq('return_dormitory'), ['week', 'day_of_week', 'end_time', 'building_id', 'building_name', 'class_name']]
    expanded = rows.merge(mapped_class_dorm_totals, on='class_name', how='left', sort=False, validate='many_to_many')
    prepared = pd.DataFrame({'week': expanded['week'], 'day_of_week': expanded['day_of_week'], 'time': expanded['end_time'].map(COURSE_END_TO_DORMITORY_ARRIVAL_TIME), 'origin_id': expanded['building_id'], 'origin_name': expanded['building_name'], 'destination_id': expanded['location_id'], 'destination_name': expanded['location_name'], 'student_count': expanded['student_count'], 'flow_type': 'return_dormitory'}, columns=arrival_PRE_FLOW_COLUMNS)
    flows = prepared.groupby(list(arrival_PRE_FLOW_GROUP_COLUMNS), sort=False, dropna=False)['student_count'].sum().reset_index()
    flows['student_count'] = flows['student_count'].astype('int64')
    return flows.loc[:, list(arrival_PRE_FLOW_COLUMNS)]

def arrival_build_dormitory_arrival_events(return_dormitory_flows: pd.DataFrame) -> pd.DataFrame:
    """将返宿舍流向汇总为宿舍到达事件。"""
    arrivals = return_dormitory_flows.groupby(['week', 'day_of_week', 'time', 'destination_id', 'destination_name'], sort=False, dropna=False)['student_count'].sum().rename('class_attendance_count').reset_index().rename(columns={'destination_id': 'building_id', 'destination_name': 'building_name'})
    arrivals['continuing_inside_count'] = 0
    arrivals['entry_count'] = arrivals['class_attendance_count']
    arrivals['from_other_buildings_count'] = arrivals['class_attendance_count']
    arrivals['from_dormitories_count'] = 0
    count_columns = ['class_attendance_count', 'continuing_inside_count', 'entry_count', 'from_other_buildings_count', 'from_dormitories_count']
    arrivals[count_columns] = arrivals[count_columns].astype('int64')
    return arrivals.loc[:, list(arrival_ENTRY_EVENT_COLUMNS)]

def arrival_combine_entry_events(teaching_entry_events: pd.DataFrame, dormitory_arrival_events: pd.DataFrame) -> pd.DataFrame:
    """合并教学楼进入事件和宿舍到达事件，并稳定排序。"""
    return pd.concat([teaching_entry_events, dormitory_arrival_events], ignore_index=True).sort_values(['week', 'day_of_week', 'time', 'building_id'], kind='mergesort', ignore_index=True)

def arrival_combine_pre_class_flows(other_building_flows: pd.DataFrame, dormitory_flows: pd.DataFrame, return_dormitory_flows: pd.DataFrame) -> pd.DataFrame:
    """合并所有室外流向类型，并确定性排序。"""
    combined = pd.concat([other_building_flows, dormitory_flows, return_dormitory_flows], ignore_index=True).loc[:, list(arrival_PRE_FLOW_COLUMNS)]
    return combined.sort_values(['week', 'day_of_week', 'time', 'destination_id', 'flow_type', 'origin_id'], kind='mergesort', ignore_index=True)

def arrival_validate_entry_event_conservation(course_entries: pd.DataFrame, entry_events: pd.DataFrame, pre_class_flows: pd.DataFrame, return_dormitory_flows: pd.DataFrame | None=None) -> list[dict[str, str]]:
    """校验输出主键及每个进入事件的人数运算和流向。"""
    issues: list[dict[str, str]] = []
    key = ['week', 'day_of_week', 'time', 'building_id']
    duplicate_key = entry_events.duplicated(key, keep=False)
    if bool(duplicate_key.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='building_entry_event', source_id='week|day_of_week|time|building_id', error_type='duplicate_output_key', error_message=f'进入事件表存在 {int(duplicate_key.sum())} 条重复主键', action='stop_generation'))
    count_columns = ['class_attendance_count', 'continuing_inside_count', 'entry_count', 'from_other_buildings_count', 'from_dormitories_count']
    if not all((is_integer_dtype(entry_events[column].dtype) for column in count_columns)):
        issues.append(make_issue(stage='building_entry_generation', record_type='building_entry_event', source_id='', error_type='invalid_student_count', error_message='进入事件表的所有人数字段必须为整数', action='stop_generation'))
    nonnegative = entry_events[count_columns].ge(0).all(axis=1)
    attendance_positive = entry_events['class_attendance_count'].gt(0)
    arithmetic_valid = entry_events['class_attendance_count'].eq(entry_events['continuing_inside_count'] + entry_events['from_other_buildings_count'] + entry_events['from_dormitories_count']) & entry_events['entry_count'].eq(entry_events['from_other_buildings_count'] + entry_events['from_dormitories_count'])
    if not bool((nonnegative & attendance_positive & arithmetic_valid).all()):
        issues.append(make_issue(stage='building_entry_generation', record_type='building_entry_event', source_id='', error_type='entry_event_count_mismatch', error_message='进入事件表存在人数关系不守恒的事件', action='stop_generation'))
    period_start_events = entry_events['building_id'].str.startswith('T') & entry_events['time'].isin(['08:00', '14:30', '19:30'])
    invalid_period_start = period_start_events & ~(entry_events['continuing_inside_count'].eq(0) & entry_events['from_other_buildings_count'].eq(0) & entry_events['entry_count'].eq(entry_events['class_attendance_count']) & entry_events['from_dormitories_count'].eq(entry_events['class_attendance_count']))
    if bool(invalid_period_start.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='building_entry_event', source_id='period_start_events', error_type='entry_event_count_mismatch', error_message='08:00、14:30、19:30 的课程必须全部从宿舍进入', action='stop_generation'))
    expected = pre_class_flows.groupby(['week', 'day_of_week', 'time', 'destination_id'], sort=False, dropna=False)['student_count'].sum().rename('flow_count').reset_index()
    actual = entry_events.rename(columns={'building_id': 'destination_id'}).loc[:, ['week', 'day_of_week', 'time', 'destination_id', 'entry_count']]
    check = actual.merge(expected, on=['week', 'day_of_week', 'time', 'destination_id'], how='outer', validate='one_to_one')
    check['flow_count'] = check['flow_count'].fillna(0).astype('int64')
    mismatches = check['entry_count'].isna() | check['entry_count'].ne(check['flow_count'])
    if bool(mismatches.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='building_entry_event', source_id='week|day_of_week|time|destination_id', error_type='entry_event_count_mismatch', error_message=f'存在 {int(mismatches.sum())} 个进入事件与课前流向人数不一致', action='stop_generation'))
    return_total = int((pre_class_flows.loc[pre_class_flows['flow_type'].eq('return_dormitory'), 'student_count'] if return_dormitory_flows is None else return_dormitory_flows['student_count']).sum())
    expected_attendance = int(course_entries['student_count'].sum()) + return_total
    if int(entry_events['class_attendance_count'].sum()) != expected_attendance:
        issues.append(make_issue(stage='building_entry_generation', record_type='building_entry_event', source_id='', error_type='global_entry_count_mismatch', error_message='全部 class_attendance_count 与 timeline 总人数不一致', action='stop_generation'))
    return issues

def arrival_validate_pre_class_flows(pre_class_flows: pd.DataFrame) -> list[dict[str, str]]:
    """校验流向主键、人数、类型及起终点约束。"""
    issues: list[dict[str, str]] = []
    key = ['week', 'day_of_week', 'time', 'origin_id', 'destination_id', 'flow_type']
    duplicate_key = pre_class_flows.duplicated(key, keep=False)
    if bool(duplicate_key.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='pre_class_flow', source_id='week|day_of_week|time|origin_id|destination_id|flow_type', error_type='duplicate_output_key', error_message=f'课前流向表存在 {int(duplicate_key.sum())} 条重复主键', action='stop_generation'))
    if not is_integer_dtype(pre_class_flows['student_count'].dtype) or pre_class_flows['student_count'].isna().any() or (not bool(pre_class_flows['student_count'].gt(0).all())):
        issues.append(make_issue(stage='building_entry_generation', record_type='pre_class_flow', source_id='', error_type='invalid_student_count', error_message='课前流向表 student_count 必须为正整数', action='stop_generation'))
    if not set(pre_class_flows['flow_type']).issubset(arrival_ALLOWED_PRE_FLOW_TYPES):
        issues.append(make_issue(stage='building_entry_generation', record_type='pre_class_flow', source_id='pre_class_flows.flow_type', error_type='invalid_flow_type', error_message='课前流向表只允许 from_other_building、from_dormitory 和 return_dormitory', action='stop_generation'))
    other_rows = pre_class_flows['flow_type'].eq('from_other_building')
    dorm_rows = pre_class_flows['flow_type'].eq('from_dormitory')
    return_rows = pre_class_flows['flow_type'].eq('return_dormitory')
    invalid_other = other_rows & (~pre_class_flows['origin_id'].fillna('').str.startswith('T') | ~pre_class_flows['destination_id'].fillna('').str.startswith('T') | pre_class_flows['origin_id'].eq(pre_class_flows['destination_id']))
    invalid_dorm = dorm_rows & (~pre_class_flows['origin_id'].fillna('').str.startswith('D') | ~pre_class_flows['destination_id'].fillna('').str.startswith('T'))
    invalid_return = return_rows & (~pre_class_flows['origin_id'].fillna('').str.startswith('T') | ~pre_class_flows['destination_id'].fillna('').str.startswith('D'))
    if bool((invalid_other | invalid_dorm | invalid_return).any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='pre_class_flow', source_id='', error_type='invalid_location_type', error_message='课前流向表包含不符合 T/D 类型约束或同楼的室外流向', action='stop_generation'))
    invalid_other_time = other_rows & ~pre_class_flows['time'].isin(DIRECT_END_TO_START_TIME.values())
    if bool(invalid_other_time.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='pre_class_flow', source_id='pre_class_flows.time', error_type='invalid_period_transition', error_message='跨教学楼课前流向须在同阶段相邻节次之间发生', action='stop_generation'))
    invalid_return_time = return_rows & ~pre_class_flows['time'].isin(COURSE_END_TO_DORMITORY_ARRIVAL_TIME.values())
    if bool(invalid_return_time.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='pre_class_flow', source_id='pre_class_flows.time', error_type='invalid_course_time', error_message='返回宿舍流向必须记录为对应课程结束后30分钟', action='stop_generation'))
    return issues

def arrival_validate_against_release_events(entry_events: pd.DataFrame, release_events: pd.DataFrame, entries: pd.DataFrame) -> list[dict[str, str]]:
    """对照释放事件校验到课和楼内续课人数。"""
    issues: list[dict[str, str]] = []
    teaching_entries = entry_events.loc[entry_events['building_id'].str.startswith('T')]
    attendance = entries.groupby(['week', 'day_of_week', 'end_time', 'building_id', 'building_name'],
                                 as_index=False)['student_count'].sum().rename(
        columns={'end_time':'release_time', 'student_count':'class_attendance_count'})
    teaching_releases = release_events.loc[release_events['building_id'].str.startswith('T')]
    release = teaching_releases.rename(columns={'time': 'release_time'})
    check = attendance.merge(release.loc[:, ['week', 'day_of_week', 'release_time', 'building_id', 'building_name', 'released_count']], on=['week', 'day_of_week', 'release_time', 'building_id', 'building_name'], how='outer', validate='one_to_one', indicator=True)
    attendance_mismatch = check['_merge'].ne('both') | check['class_attendance_count'].ne(check['released_count'])
    if bool(attendance_mismatch.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='week|day_of_week|time|building_id', error_type='release_attendance_mismatch', error_message=f'课程开始事件与对应释放事件的键或人数不一致：{int(attendance_mismatch.sum())} 条', action='stop_generation'))
    continuation = teaching_entries.loc[teaching_entries['time'].isin(arrival_START_TO_PREVIOUS_END_TIME), ['week', 'day_of_week', 'time', 'building_id', 'continuing_inside_count']].copy()
    continuation['previous_end_time'] = continuation['time'].map(arrival_START_TO_PREVIOUS_END_TIME)
    previous_release = teaching_releases.assign(previous_end_time=teaching_releases['time'], expected_continuing=teaching_releases['released_count'] - teaching_releases['exit_count']).loc[:, ['week', 'day_of_week', 'previous_end_time', 'building_id', 'expected_continuing']]
    continuation_check = continuation.merge(previous_release, on=['week', 'day_of_week', 'previous_end_time', 'building_id'], how='left', validate='one_to_one')
    continuation_check['expected_continuing'] = continuation_check['expected_continuing'].fillna(0).astype('int64')
    continuation_mismatch = continuation_check['continuing_inside_count'].ne(continuation_check['expected_continuing'])
    if bool(continuation_mismatch.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='week|day_of_week|time|building_id', error_type='continuing_inside_mismatch', error_message=f'进入事件楼内续留人数与上一释放事件留楼人数不一致：{int(continuation_mismatch.sum())} 条', action='stop_generation'))
    return issues

def arrival_validate_against_post_class_flows(pre_class_flows: pd.DataFrame, post_class_flows: pd.DataFrame) -> list[dict[str, str]]:
    """校验直接流向的对应关系和时段级宿舍人数平衡。"""
    issues: list[dict[str, str]] = []
    pre_other = pre_class_flows.loc[pre_class_flows['flow_type'].eq('from_other_building'), ['week', 'day_of_week', 'time', 'origin_id', 'destination_id', 'student_count']]
    post_other = post_class_flows.loc[post_class_flows['flow_type'].eq('next_class'), ['week', 'day_of_week', 'time', 'origin_id', 'destination_id', 'student_count']].copy()
    post_other['time'] = post_other['time'].map(DIRECT_END_TO_START_TIME)
    mirror = pre_other.merge(post_other, on=['week', 'day_of_week', 'time', 'origin_id', 'destination_id'], how='outer', suffixes=('_pre', '_post'), validate='one_to_one', indicator=True)
    other_mismatch = mirror['_merge'].ne('both') | mirror['student_count_pre'].ne(mirror['student_count_post'])
    if bool(other_mismatch.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='week|day_of_week|time|origin_id|destination_id', error_type='other_building_flow_mismatch', error_message=f'课前跨楼流向与课后 next_class 镜像不一致：{int(other_mismatch.sum())} 条', action='stop_generation'))
    mirror_columns = ['week', 'day_of_week', 'time', 'origin_id', 'destination_id', 'student_count']
    for flow_type, error_type in (('from_dormitory', 'dormitory_departure_flow_mismatch'), ('return_dormitory', 'dormitory_return_flow_mismatch')):
        pre_side = pre_class_flows.loc[pre_class_flows['flow_type'].eq(flow_type), mirror_columns]
        post_side = post_class_flows.loc[post_class_flows['flow_type'].eq(flow_type), mirror_columns].copy()
        if flow_type == 'from_dormitory':
            post_side['time'] = post_side['time'].map(DORMITORY_DEPARTURE_TO_COURSE_START_TIME)
        elif flow_type == 'return_dormitory':
            post_side['time'] = post_side['time'].map(COURSE_END_TO_DORMITORY_ARRIVAL_TIME)
        exact = pre_side.merge(post_side, on=mirror_columns[:-1], how='outer', suffixes=('_pre', '_post'), validate='one_to_one', indicator=True)
        mismatch = exact['_merge'].ne('both') | exact['student_count_pre'].ne(exact['student_count_post'])
        if bool(mismatch.any()):
            issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='week|day_of_week|time|origin_id|destination_id', error_type=error_type, error_message=f'{flow_type} 在课前表和课后表中不完全镜像', action='stop_generation'))
    pre_dorm_rows = pre_class_flows.loc[pre_class_flows['flow_type'].eq('from_dormitory')].copy()
    pre_dorm_rows['period'] = pre_dorm_rows['time'].map(PERIOD_BY_ENTRY_TIME)
    post_dorm_rows = post_class_flows.loc[post_class_flows['flow_type'].eq('return_dormitory')].copy()
    post_dorm_rows['period'] = post_dorm_rows['time'].map(PERIOD_BY_RETURN_TIME)
    pre_dorm = pre_dorm_rows.groupby(['week', 'day_of_week', 'period', 'origin_id'], sort=False, dropna=False)['student_count'].sum().rename('entry_count').reset_index().rename(columns={'origin_id': 'dormitory_id'})
    post_dorm = post_dorm_rows.groupby(['week', 'day_of_week', 'period', 'destination_id'], sort=False, dropna=False)['student_count'].sum().rename('return_count').reset_index().rename(columns={'destination_id': 'dormitory_id'})
    dorm_balance = pre_dorm.merge(post_dorm, on=['week', 'day_of_week', 'period', 'dormitory_id'], how='outer', validate='one_to_one')
    dorm_mismatch = dorm_balance['entry_count'].isna() | dorm_balance['return_count'].isna() | dorm_balance['entry_count'].ne(dorm_balance['return_count'])
    if bool(dorm_mismatch.any()):
        issues.append(make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='week|day_of_week|period|dormitory_id', error_type='dormitory_period_balance_mismatch', error_message=f'存在周/日/宿舍级进入与返回人数不一致：{int(dorm_mismatch.sum())} 条', action='stop_generation'))
    return issues

def arrival_validate_class_period_conservation(course_entries: pd.DataFrame) -> list[dict[str, str]]:
    """校验每条班级时段链均有一次宿舍出发和返程。"""
    prepared = course_entries.copy()
    prepared['period'] = prepared['start_slot'].map(PERIOD_BY_START_SLOT)
    key = ['week', 'day_of_week', 'class_name', 'period']
    entries = prepared.loc[prepared['entry_source_type'].eq('from_dormitory')].groupby(key, sort=False, dropna=False)['student_count'].sum().rename('entry_count').reset_index()
    returns = prepared.loc[prepared['movement_type'].eq('return_dormitory')].groupby(key, sort=False, dropna=False)['student_count'].sum().rename('return_count').reset_index()
    check = entries.merge(returns, on=key, how='outer', validate='one_to_one')
    mismatch = check['entry_count'].isna() | check['return_count'].isna() | check['entry_count'].ne(check['return_count'])
    if not bool(mismatch.any()):
        return []
    return [make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='week|day_of_week|class_name|period', error_type='class_period_balance_mismatch', error_message=f'存在 {int(mismatch.sum())} 个班级阶段的宿舍进入与返回人数不一致', action='stop_generation')]

def arrival_validate_global_conservation(course_entries: pd.DataFrame, entry_events: pd.DataFrame, pre_class_flows: pd.DataFrame, release_events: pd.DataFrame, post_class_flows: pd.DataFrame) -> list[dict[str, str]]:
    """校验所有必需的全局人数等式。"""
    attendance = int(entry_events['class_attendance_count'].sum())
    continuing = int(entry_events['continuing_inside_count'].sum())
    entry = int(entry_events['entry_count'].sum())
    from_other = int(entry_events['from_other_buildings_count'].sum())
    from_dormitory = int(entry_events['from_dormitories_count'].sum())
    pre_total = int(pre_class_flows['student_count'].sum())
    timeline_total = int(course_entries['student_count'].sum())
    release_total = int(release_events['released_count'].sum())
    exit_total = int(release_events['exit_count'].sum())
    post_next = int(post_class_flows.loc[post_class_flows['flow_type'].eq('next_class'), 'student_count'].sum())
    post_return = int(post_class_flows.loc[post_class_flows['flow_type'].eq('return_dormitory'), 'student_count'].sum())
    post_departure = int(post_class_flows.loc[post_class_flows['flow_type'].eq('from_dormitory'), 'student_count'].sum())
    equalities = (attendance == continuing + entry, entry == from_other + from_dormitory, entry == pre_total, from_other == post_next + post_return, from_dormitory == post_departure, attendance == timeline_total + post_return, attendance == release_total, entry == exit_total, pre_total == post_next + post_return + post_departure == int(post_class_flows['student_count'].sum()))
    if all(equalities):
        return []
    return [make_issue(stage='building_entry_generation', record_type='cross_table_validation', source_id='', error_type='global_entry_count_mismatch', error_message='全局人数不守恒：attendance、continuing、entry、两类来源、课前流向、timeline、释放事件或课后流向之间存在差异', action='stop_generation')]
