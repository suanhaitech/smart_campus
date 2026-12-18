"""需求应用用例；运行生命周期由编排管理，来源输入须显式指定。"""
from __future__ import annotations
from campus_traffic.file_io import filesystem_path
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

DEMAND_FILES = ('activity_flows.csv', 'meal_cohorts.csv', 'meal_legs.csv', 'station_demand_base.csv', 'od_demand_base.csv')

@dataclass(frozen=True)
class DemandInputs:
    preprocessing_run: Path

@dataclass(frozen=True)
class DemandValidationInputs:
    preprocessing_run: Path
    demand_dir: Path
    statistics_path: Path | None = None


@dataclass(frozen=True)
class DemandArtifacts:
    directory: Path

    @property
    def paths(self):
        return tuple(self.directory / name for name in DEMAND_FILES)


@contextmanager
def _diagnostic_boundary(output_dir, stage):
    from campus_traffic.contracts import make_issue
    from campus_traffic.file_io import append_validation_report
    output_dir = Path(output_dir)
    filesystem_path(output_dir).mkdir(parents=True, exist_ok=True)
    try:
        yield output_dir
    except Exception as error:
        issues = getattr(error, 'issues', None) or [getattr(error, 'issue', None) or make_issue('processing', 'processing_error', str(error), stage=stage)]
        append_validation_report(output_dir / 'validation_report.csv', issues)
        raise
    else:
        (filesystem_path(output_dir / 'validation_report.csv')).unlink(missing_ok=True)

def _check_output(output_dir, inputs):
    output = Path(output_dir).resolve()
    for source in inputs:
        source = Path(source).resolve()
        if source == output or source.is_relative_to(output) or output.is_relative_to(source):
            raise ValueError('输出目录不能覆盖或嵌套来源数据目录')

def _catalogs(preprocessing_run):
    from .read_demand_inputs import read_model_catalogs
    spatial = Path(preprocessing_run) / 'spatial'
    return read_model_catalogs(spatial/'locations.geojson', spatial/'xiaobai-stops.geojson')

def _calculate_existing(inputs, model):
    import pandas as pd
    from .prediction.calculate_boarding_demand import calculate_demand
    from .read_demand_inputs import load_flow_input
    _, _, coordinates, ids, mapping, _ = _catalogs(inputs.preprocessing_run)
    result = calculate_demand(load_flow_input(inputs.demand_dir/'activity_flows.csv'), coordinates, ids, mapping, model)
    for name, calculated in [('station_demand_base.csv',result.stations),('od_demand_base.csv',result.od_output)]:
        actual = pd.read_csv(filesystem_path(inputs.demand_dir/name), encoding='utf-8-sig')
        pd.testing.assert_frame_equal(actual, calculated, check_dtype=False, rtol=0, atol=1e-9)
    return result

def prepare_demand(inputs, scenario_config, model_config, output_dir):
    import pandas as pd
    from .scenarios.build_scenario_flows import build_scenario_flows
    from .prediction.calculate_boarding_demand import calculate_demand
    from .read_demand_inputs import load_geojson
    from .write_demand_outputs import publish_frames
    _check_output(output_dir, [inputs.preprocessing_run])
    with _diagnostic_boundary(output_dir, 'course_driven_station_demand') as output:
        source = Path(inputs.preprocessing_run)
        locations, _, coordinates, ids, mapping, _ = _catalogs(source)
        activity = build_scenario_flows(
            pd.read_csv(filesystem_path(source/'preprocessing/final/post_class_flows.csv'),encoding='utf-8-sig'),
            pd.read_csv(filesystem_path(source/'preprocessing/intermediate/class_schedule_timeline.csv'),encoding='utf-8-sig'),
            pd.read_csv(filesystem_path(source/'preprocessing/intermediate/class_dorm_distribution.csv'),encoding='utf-8-sig'),
            locations, load_geojson(source/'spatial/road-nodes.geojson','road_nodes'),
            load_geojson(source/'spatial/road-edges.geojson','road_edges'), scenario_config)
        if scenario_config.meal_enabled and not activity.cohorts.student_count.eq(activity.cohorts.actual_canteen_count+activity.cohorts.dorm_meal_count).all():
            raise ValueError('食堂分流人数不守恒')
        result = calculate_demand(activity.flows,coordinates,ids,mapping,model_config)
        from campus_traffic.contracts import DEMAND_EVENT_TIMES
        outside = activity.flows.loc[~activity.flows.time.isin(DEMAND_EVENT_TIMES)]
        total = int(activity.flows.student_count.sum())
        excluded = int(outside.student_count.sum())
        covered = int(result.od.student_count.sum())
        if total != excluded + covered:
            raise ValueError("运营内外人数不守恒")
        summary = pd.DataFrame([dict(activity=total, non_service=excluded, in_service=covered,
                                     boarding=result.stations.expected_boarding_count.sum())])
        publish_frames([(output/'non_service_flows.csv', outside),
                        (output/'demand_conservation_report.csv', summary)])
        publish_frames(zip((output/name for name in DEMAND_FILES),(activity.flows,activity.cohorts,activity.legs,result.stations,result.od_output)))
    return DemandArtifacts(output)


def validate_written_demand(inputs, scenario_config, model_config, artifacts):
    import pandas as pd
    from .scenarios.build_scenario_flows import build_scenario_flows
    from .read_demand_inputs import load_geojson
    output=artifacts.directory
    metrics=validate_existing_demand(DemandValidationInputs(inputs.preprocessing_run,output),model_config)
    source=Path(inputs.preprocessing_run)
    locations,*_= _catalogs(source)
    activity=build_scenario_flows(pd.read_csv(filesystem_path(source/'preprocessing/final/post_class_flows.csv'),encoding='utf-8-sig'),pd.read_csv(filesystem_path(source/'preprocessing/intermediate/class_schedule_timeline.csv'),encoding='utf-8-sig'),pd.read_csv(filesystem_path(source/'preprocessing/intermediate/class_dorm_distribution.csv'),encoding='utf-8-sig'),locations,load_geojson(source/'spatial/road-nodes.geojson','road_nodes'),load_geojson(source/'spatial/road-edges.geojson','road_edges'),scenario_config)
    for name,frame in zip(DEMAND_FILES[:3],(activity.flows,activity.cohorts,activity.legs)):
        actual=pd.read_csv(filesystem_path(output/name),encoding='utf-8-sig',keep_default_na=False)
        expected=frame.fillna('')
        # 保留审计字段中的空字符串，避免 read_csv 将其转换为 NaN。
        pd.testing.assert_frame_equal(actual,expected,check_dtype=False,rtol=0,atol=1e-9)
    return metrics


def validate_existing_demand(inputs, model_config):
    """复核已完成的候选乘车需求，不重新构建情景。"""
    import pandas as pd
    from .scenarios.build_meal_flows import validate_meal_conservation
    frames=[pd.read_csv(filesystem_path(inputs.demand_dir/name),encoding='utf-8-sig') for name in ('activity_flows.csv','meal_cohorts.csv','meal_legs.csv')]
    validate_meal_conservation(*frames)
    result=_calculate_existing(inputs,model_config)
    return {'activity_rows':len(result.od),'expected_boarding_count':float(result.stations.expected_boarding_count.sum())}
