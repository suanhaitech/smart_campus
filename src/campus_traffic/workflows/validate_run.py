"""在运行验收时调用预处理与需求模块的业务校验。"""
from campus_traffic.file_io import filesystem_path
from pathlib import Path
from campus_traffic.preprocessing.prepare_data import SpatialArtifacts, CourseArtifacts, validate_written_course_data


def validate_run(run_dir: Path) -> dict:
    spatial, courses = SpatialArtifacts(run_dir / 'spatial'), CourseArtifacts(run_dir / 'preprocessing')
    missing = [str(p) for p in (*spatial.paths, *courses.paths) if not filesystem_path(p).is_file()]
    if missing:
        raise ValueError(f'预处理产物缺失：{missing}')
    from campus_traffic.preprocessing.prepare_data import validate_written_spatial_data
    return {**validate_written_course_data(spatial, courses),**validate_written_spatial_data(spatial)}


def validate_application_run(config,run_dir,*,include_convergence_plot=True):
    from campus_traffic.demand.prepare_demand import DemandInputs,DemandArtifacts,validate_written_demand
    from campus_traffic.scheduling.prepare_schedule import SchedulingInputs,SchedulingArtifacts,validate_written_schedule
    from campus_traffic.visualization.prepare_visualization import VisualizationInputs,VisualizationArtifacts,validate_written_visualization
    base=run_dir/'base_data';demand=run_dir/'demand';schedule=run_dir/'scheduling'
    scheduling_artifacts = SchedulingArtifacts(
        schedule, config.scheduling.allocation_method, include_convergence_plot=include_convergence_plot
    )
    return {'preprocessing':validate_run(base),
        'demand':validate_written_demand(DemandInputs(base),config.scenario,config.model,DemandArtifacts(demand/'scenarios'/config.scenario.id)),
        'scheduling':validate_written_schedule(SchedulingInputs(demand,base,config.scenario.id,config.route_table),config.scheduling,scheduling_artifacts),
        'visualization':validate_written_visualization(VisualizationInputs(base,demand/'scenarios'/config.scenario.id,schedule,config.scenario.id,config.scheduling.allocation_method,run_dir.name),VisualizationArtifacts(run_dir/'visualization'))}
