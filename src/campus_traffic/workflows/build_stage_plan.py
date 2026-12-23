"""构建从原始工作簿到地图快照的应用执行阶段。"""
from __future__ import annotations
import sys
from dataclasses import asdict
from pathlib import Path
from campus_traffic.file_io import write_json
from campus_traffic.preprocessing.write_data_outputs import SPATIAL_FILES, COURSE_FILES
from .execute_stage import Stage
from .run_config import RunConfig


def build_stage_plan(config: RunConfig, run_dir: Path) -> tuple[Stage, ...]:
    command = (sys.executable, '-m', 'campus_traffic.preprocessing.command_line')
    spatial_dir, course_dir = run_dir / 'spatial', run_dir / 'preprocessing'
    spatial = config.spatial
    courses = config.courses
    return (
        Stage('spatial_data', command + ('spatial', '--location-input', str(spatial.locations), '--road-node-input', str(spatial.road_nodes), '--road-edge-input', str(spatial.road_edges), '--station-input', str(spatial.xiaobai_stops), '--output-dir', str(spatial_dir)), run_dir, tuple(asdict(spatial).values()), tuple(spatial_dir/name for name in SPATIAL_FILES)),
        Stage('course_data', command + ('courses', '--course-schedule', str(courses.course_schedule), '--student-data', str(courses.student_data), '--student-sheet', courses.student_sheet, '--spatial-dir', str(spatial_dir), '--output-dir', str(course_dir)), run_dir, (courses.course_schedule, courses.student_data, spatial_dir/'locations.geojson'), tuple(course_dir/name for name in COURSE_FILES)),
    )


def build_demand_stage(config, base, demand):
    from campus_traffic.demand.prepare_demand import DEMAND_FILES
    model = demand / "parameters/model.json"
    scenario = demand / "parameters" / f"{config.scenario.id}.json"
    output = demand / "scenarios" / config.scenario.id
    command = (sys.executable, "-m", "campus_traffic.demand.command_line", "prepare",
               "--preprocessing-run", str(base), "--model-config", str(model),
               "--scenario-config", str(scenario), "--output-dir", str(output))
    return Stage(f"{config.scenario.id}:demand", command, demand, (model, scenario),
                 tuple(output / name for name in DEMAND_FILES))


def build_scheduling_stage_plan(config,run_dir,*,include_convergence_plot=True):
    from campus_traffic.scheduling.prepare_schedule import ROUTE_FILES,SchedulingArtifacts,allocation_files
    ALLOCATION_FILES=allocation_files(config.scheduling.allocation_method)
    command=(sys.executable,'-m','campus_traffic.scheduling.command_line')
    parameters=run_dir/'parameters/scheduling.json'
    common=('--parameters',str(parameters))
    routes,allocation,v6=run_dir/'routes',run_dir/'allocation',run_dir/'v6'
    artifacts=SchedulingArtifacts(run_dir, config.scheduling.allocation_method,
                                  include_convergence_plot=include_convergence_plot)
    v6_outputs=tuple(path for path in artifacts.paths if path.parent == v6)
    plot_option=() if include_convergence_plot else ('--no-convergence-plot',)
    return (
        Stage('route_catalogs',command+('routes',)+common+('--output-dir',str(routes)),run_dir,(parameters,),tuple(routes/name for name in ROUTE_FILES)),
        Stage('line_demand',command+('allocate',)+common+('--routes-dir',str(routes),'--output-dir',str(allocation)),run_dir,(parameters,*(routes/name for name in ROUTE_FILES)),tuple(allocation/name for name in ALLOCATION_FILES)),
        Stage('v6_schedule',command+('solve',)+common+('--routes-dir',str(routes),'--allocation-dir',str(allocation),'--output-dir',str(v6))+plot_option,run_dir,(parameters,*(routes/name for name in ROUTE_FILES),*(allocation/name for name in ALLOCATION_FILES)),v6_outputs),
    )



def build_visualization_stage(inputs, run_dir, parameters):
    from campus_traffic.visualization.read_visualization_inputs import SNAPSHOT_FILES
    output=run_dir/'visualization'
    return Stage('visualization',(sys.executable,'-m','campus_traffic.visualization.command_line','prepare','--parameters',str(parameters),'--output-dir',str(output)),run_dir,(*inputs.paths,parameters),tuple(output/name for name in SNAPSHOT_FILES))


def write_demand_parameters(config, run_dir, scenario):
    demand = run_dir / 'demand'
    write_json(demand/'parameters/model.json',config.model.snapshot())
    write_json(demand/'parameters'/f'{config.scenario.id}.json',scenario)


def write_schedule_parameters(config, run_dir):
    from campus_traffic.visualization.read_visualization_inputs import VisualizationInputs
    base=run_dir/'base_data';demand=run_dir/'demand';schedule=run_dir/'scheduling'
    parameters={'demand_run':'../demand','preprocessing_run':'../base_data','scenario_id':config.scenario.id,'route_table':str(config.route_table),'scheduling':config.scheduling.snapshot()}
    write_json(schedule/'parameters/scheduling.json',parameters)
    inputs=VisualizationInputs(base,demand/'scenarios'/config.scenario.id,schedule,config.scenario.id,config.scheduling.allocation_method,run_dir.name)
    write_json(run_dir/'parameters/visualization.json',inputs.snapshot(run_dir))
    return inputs


def build_application_stage_plan(config,run_dir,*,include_convergence_plot=True):
    from dataclasses import replace
    base=run_dir/'base_data';demand=run_dir/'demand';schedule=run_dir/'scheduling'
    write_demand_parameters(config, run_dir, config.snapshot()['scenario'])
    inputs = write_schedule_parameters(config, run_dir)
    stages=(*build_stage_plan(config.preprocessing,base),build_demand_stage(config,base,demand),
            *build_scheduling_stage_plan(config,schedule,include_convergence_plot=include_convergence_plot),
            build_visualization_stage(inputs,run_dir,run_dir/'parameters/visualization.json'))
    return tuple(replace(stage,cwd=run_dir) for stage in stages)
