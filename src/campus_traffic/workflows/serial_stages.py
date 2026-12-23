"""Independent stage workers. Keep raw workbooks and their paths out of the handoff."""
import json
import os
import shutil
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from campus_traffic.file_io import sha256_file, write_json
from campus_traffic.visualization.read_visualization_inputs import read_json, SNAPSHOT_FILES
from . import build_stage_plan as plan
from .execute_stage import execute_stage
from .run_lifecycle import _check_environment, _publish_task_snapshot
from .serial_workspace import BASE, DEMAND, publish, verify, workspace
from .validate_run import validate_application_run, validate_run
from .visualization_run_config import load_application_config


def execute(root, stages):
    for stage in stages:
        record = execute_stage(replace(stage, cwd=root), root / "logs/pipeline.log", dict(os.environ))
        print(f"{stage.name} {record['duration_seconds']} s", file=sys.stderr)


def base_files(root):
    from campus_traffic.preprocessing.write_data_outputs import COURSE_FILES, SPATIAL_FILES
    return [root / "inputs/route_table.xlsx", root / "parameters/model.json",
            *(root / "base_data/spatial" / f for f in SPATIAL_FILES),
            *(root / "base_data/preprocessing" / f for f in COURSE_FILES)]


def preprocess(root, storage, **files):
    _check_environment()
    if Path(storage).resolve(strict=True) != root.parent.parent:
        raise ValueError("任务目录不匹配")
    root.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "config.json"
        write_json(path, dict(schema_version=2, kind="application", inputs=files,
                              preprocessing={"student_sheet": "sheet1"}, demand={"scenarios": ["S2"]},
                              output_root=str(root)))
        config = load_application_config(path)
    route, parameters, *_ = base_files(root)
    route.parent.mkdir()
    shutil.copyfile(config.route_table, route)
    params = config.snapshot()
    from campus_traffic.contracts import PROFILE
    write_json(parameters, {**{k: params[k] for k in ("scenario", "demand_model", "scheduling")},
                            "profile": PROFILE})
    execute(root, plan.build_stage_plan(config.preprocessing, root / "base_data"))
    validate_run(root / "base_data")
    if any(sha256_file(p) != digest for p, digest in config.source_hashes.items()) or (
            sha256_file(route) != config.source_hashes[config.route_table]):
        raise ValueError("输入或线路副本已改变")
    return {"preprocessing_manifest": publish(root, BASE, base_files(root))}


def config_from_base(root, port):
    from campus_traffic.contracts import PROFILE
    from campus_traffic.demand.scenarios.scenario_config import parse_scenario
    from campus_traffic.demand.prediction.demand_model_config import parse_demand_model
    from campus_traffic.scheduling.scheduling_config import SchedulingConfig
    files = base_files(root)
    if verify(root, BASE, port) != {p.relative_to(root).as_posix() for p in files}:
        raise ValueError("预处理清单不完整")
    params = read_json(files[1])
    if params["profile"] != json.loads(json.dumps(PROFILE)) or params["scenario"]["id"] != "S2":
        raise ValueError("学期或情景与上游不一致")
    return SimpleNamespace(route_table=files[0], scenario=parse_scenario(params["scenario"]),
                           model=parse_demand_model(params["demand_model"]),
                           scheduling=SchedulingConfig.from_dict(params["scheduling"]))


def demand_files(root):
    from campus_traffic.demand.prepare_demand import DEMAND_FILES
    return [root / "demand/scenarios/S2" / name for name in (
        *DEMAND_FILES, "non_service_flows.csv", "demand_conservation_report.csv")]


def predict(root, preprocessing_manifest):
    from campus_traffic.demand.prepare_demand import DemandInputs, DemandArtifacts, validate_written_demand
    config = config_from_base(root, preprocessing_manifest)
    demand = root / "demand"
    demand.mkdir()
    base = root / "base_data"
    plan.write_demand_parameters(config, root, read_json(root / "parameters/model.json")["scenario"])
    execute(root, [plan.build_demand_stage(config, base, demand)])
    validate_written_demand(DemandInputs(base), config.scenario, config.model,
                            DemandArtifacts(demand / "scenarios/S2"))
    verify(root, BASE, preprocessing_manifest)
    return {"demand_manifest": publish(root, DEMAND, demand_files(root))}


def allocate(root, demand_manifest):
    from campus_traffic.visualization.validate_snapshot import validate_snapshot
    if verify(root, DEMAND, demand_manifest) != {p.relative_to(root).as_posix() for p in demand_files(root)}:
        raise ValueError("需求清单不完整")
    config = config_from_base(root, root / BASE)
    task = root.parent.parent
    schedule = root / "scheduling"
    schedule.mkdir()
    inputs = plan.write_schedule_parameters(config, root)
    execute(root, (*plan.build_scheduling_stage_plan(config, schedule, include_convergence_plot=False),
                   plan.build_visualization_stage(inputs, root, root / "parameters/visualization.json")))
    validate_application_run(config, root, include_convergence_plot=False)
    verify(root, DEMAND, demand_manifest)
    if any((task / n).exists() for n in (*SNAPSHOT_FILES, "description.json")):
        raise FileExistsError("任务目录已包含其他结果，请使用新目录")
    _publish_task_snapshot(root / "visualization", task)
    validate_snapshot(task)
    if os.environ.get("CAMPUS_WORKER_CLEANUP") == "1":
        if workspace() != root or read_json(task / "snapshot.json")["source_run_id"] != root.name:
            raise ValueError("清理前运行编号校验失败")
        shutil.rmtree(root)
        if not any(root.parent.iterdir()):
            root.parent.rmdir()
    return {"snapshot_manifest": str(task / "snapshot.json"), "storage": str(task)}


if __name__ == "__main__":
    stage, request, result = sys.argv[1:]
    handler = {"preprocessing": preprocess, "demand_prediction": predict, "fleet_allocation": allocate}[stage]
    write_json(Path(result), handler(workspace(), **read_json(Path(request))))
