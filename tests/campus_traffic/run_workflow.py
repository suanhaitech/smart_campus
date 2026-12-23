"""Run the saved campus traffic workflow through CGraph in a fresh task directory."""
import argparse
import os
from pathlib import Path
import shutil
import sys
import time
import uuid

import cgraph

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from campus_traffic.visualization.read_visualization_inputs import read_json
from campus_traffic.visualization.validate_snapshot import validate_snapshot
from campus_traffic.workflows.serial_workspace import workspace
from campus_traffic.workflows.visualization_run_config import load_application_config

GRAPH = ROOT / "tests/workflows/campus_traffic_serial.json"
DEFAULT_CONFIG = ROOT / "src/campus_traffic/configs/application.local.json"


def create_task(storage, output_root, run_id):
    task = storage.resolve() if storage is not None else output_root / "serial" / run_id
    task.mkdir(parents=True, exist_ok=False)
    return task


def main():
    parser = argparse.ArgumentParser(description="本地四节点串行配车，使用新任务目录")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG,
                        help="默认读取 src/campus_traffic/configs/application.local.json")
    parser.add_argument("--storage", type=Path,
                        help="指定尚不存在的任务目录，默认使用配置中的 output_root/serial/<运行编号>")
    args = parser.parse_args()
    if not args.config.is_file():
        parser.error(f"找不到配置 {args.config}，请从 application.example.json 创建本地配置或使用 --config 指定文件")
    config = load_application_config(args.config)
    raw = read_json(args.config)
    if (raw["schema_version"] != 2 or raw["preprocessing"]["student_sheet"] != "sheet1"
            or raw["demand"].get("model") or raw.get("scheduling")
            or raw["demand"]["scenarios"] != ["S2"]):
        parser.error("当前七表接口仅支持版本 2、sheet1、S2 和默认模型及调度参数")
    from nodes.campus_traffic import catalog
    document = read_json(GRAPH)
    for node in document["nodes"]:
        catalog.get_type(node["source"])
    run = cgraph.load_graph(document).lambdify()
    run_id = uuid.uuid4().hex
    try:
        task = create_task(args.storage, config.output_root, run_id)
    except FileExistsError as error:
        parser.error(f"路径已存在，无法创建任务目录 {error.filename}，请改用新目录或省略 --storage")
    os.environ.update(CAMPUS_TASK_ROOT=str(task), CAMPUS_RUN_ID=run_id)
    root = workspace()
    print(f"任务目录 {task}", flush=True)
    print(f"运行编号 {root.name}", flush=True)
    start = time.monotonic()
    result = run(**config.snapshot()["inputs"], storage=str(task))
    if Path(result) != task / "description.json" or read_json(Path(result)) != {"type": "campus-map"}:
        raise ValueError("地图标识无效")
    if read_json(task / "snapshot.json")["source_run_id"] != root.name:
        raise ValueError("快照运行编号不一致")
    if workspace() != root:
        raise ValueError("工作目录发生改变")
    shutil.rmtree(root)
    if not any(root.parent.iterdir()):
        root.parent.rmdir()
    validate_snapshot(task)
    print(f"地图校验完成 {result}，总用时 {time.monotonic()-start:.2f} s")


if __name__ == "__main__":
    main()
