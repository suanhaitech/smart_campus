import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode, urlsplit, urlunsplit

from cgraph.library import DataPort, ExeNodeType

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "src/campus_traffic/campus-map/public/data"


def workbook(name, title, contents, reason):
    return DataPort(
        name=name, display_name=title, dtype="file", semantic_type=name,
        description=f"必填工作簿。{contents}", extensions={"why_no_default": reason},
    )


class VehicleAllocation(ExeNodeType):
    id = "campus_traffic.vehicle_allocation"
    version = "3.0.0"
    display_name = "校园交通分析与车辆配置"
    category = "optimization.result"
    description = (
        "根据排课、住宿和校园空间数据，在 S2 就餐情景下估计乘车需求，"
        "通过 V6 弹性配车为三条固定线路计算分时车辆数，并返回本次运行的结果。"
    )
    tags = ("campus-traffic", "fixed-route", "fleet-allocation", "genetic-algorithm")
    extensions = {"semantic_role": ["solver"], "physics_domains": ["general"]}
    workbook_inputs = (
        workbook("course_schedule", "排课数据", "提供主修课表，默认第2至18周工作日、第1至11节。地点可直接填标准楼栋名称。",
                 "缺少课表就无法生成教学活动。"),
        workbook("student_data", "学生及住宿数据", "从 sheet1 按班级和楼栋名称统计行政班人数及住宿分布，学号仅用于查重。",
                 "缺少住宿分布就无法估计宿舍起讫需求。"),
        workbook("locations", "校园地点数据", "提供教学楼、宿舍和食堂等地点标识和坐标。",
                 "缺少地点数据就无法定位活动起讫点。"),
        workbook("road_nodes", "道路节点数据", "提供道路节点标识和坐标。",
                 "缺少节点就无法定位路段端点。"),
        workbook("road_edges", "道路边数据", "提供路段及其端点连接关系。",
                 "缺少道路边就无法解析线路路径和距离。"),
        workbook("xiaobai_stops", "小白站点数据", "提供站点标识、坐标及服务建筑关联。",
                 "缺少站点就无法将活动需求关联至乘车站点。"),
        workbook("route_table", "小白固定线路数据", "从 Sheet1 读取三条线路的站点和道路边序列。",
                 "缺少线路序列就无法分配直达需求和车辆。"),
    )
    inputs = (
        *workbook_inputs,
        DataPort(
            name="storage", display_name="任务结果目录", dtype="file",
            semantic_type="task_output_directory",
            description="平台运行时连接开始节点的存储端口，提供可写任务目录。本地运行可留空。",
        ),
    )
    outputs = (
        DataPort(
            name="result", display_name="分时线路车辆配置结果", dtype="dict",
            semantic_type="time_window_vehicle_allocation_result",
            description="run_id 标识运行。map_url 为地图链接或 null。接入任务结果目录时返回快照目录的相对路径 snapshot_dir。",
        ),
        DataPort(
            name="snapshot_manifest", display_name="校园交通快照清单", dtype="file",
            semantic_type="campus_traffic_snapshot_manifest",
            description="本次完成运行的 snapshot.json，可连到校园地图可视化节点。",
        ),
    )

    @staticmethod
    def run(*, storage=None, **files):
        paths = {}
        for port in VehicleAllocation.workbook_inputs:
            key, title = port.name, port.display_name
            value = files.get(key)
            if not isinstance(value, (str, os.PathLike)) or not value:
                raise ValueError(f"缺少必填文件：{title}")
            try:
                path = Path(value).resolve(strict=True)
                with path.open("rb") as stream:
                    stream.read(1)
            except (OSError, ValueError) as error:
                raise ValueError(f"{title}无法读取：{error}") from error
            paths[key] = str(path)
        task_dir = None
        if storage not in (None, ""):
            try:
                task_dir = Path(storage).resolve(strict=True)
                if not task_dir.is_dir():
                    raise ValueError("需要目录路径")
            except (OSError, TypeError, ValueError) as error:
                raise ValueError(f"任务结果目录无效：{error}") from error
        map_data = os.environ.get("CAMPUS_TRAFFIC_MAP_DATA_DIR")
        if task_dir is None:
            output_root = Path(os.environ.get("CAMPUS_TRAFFIC_OUTPUT_ROOT") or ROOT / "runs").resolve()
            map_data = map_data or DATA
        else:
            # Keep task-local workbook inputs outside the config's reserved output subtree.
            output_root = task_dir / "runs"
        map_data_dir = Path(map_data).resolve() if map_data else None
        if map_data_dir is not None:
            if task_dir is not None and map_data_dir.is_relative_to(task_dir):
                raise ValueError("独立网页的发布目录必须位于任务结果目录之外")
            base = urlsplit(os.environ.get("CAMPUS_TRAFFIC_MAP_URL", "http://127.0.0.1:5173/"))
            if base.scheme not in ("http", "https") or not base.netloc or base.query or base.fragment:
                raise ValueError("地图地址需要完整的 HTTP(S) 页面地址，不含查询或片段")
        config = {"schema_version": 2, "kind": "application", "inputs": paths,
                  "preprocessing": {"student_sheet": "sheet1"}, "demand": {"scenarios": ["S2"]},
                  "output_root": str(output_root), "publication": {"enabled": False}}
        with TemporaryDirectory(prefix="campus-n01-") as temp:
            config_file = Path(temp) / "application.json"
            config_file.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
            result_file = Path(temp) / "result.json"
            source_root = ROOT / "src"
            if not (source_root / "campus_traffic" / "__init__.py").is_file():
                raise RuntimeError(f"N01 缺少本仓应用源码：{source_root}")
            # A cgraph host can already have another campus_traffic package loaded.
            # Resolve application imports in a fresh interpreter for this run.
            environment = {**os.environ, "PYTHONPATH": str(source_root), "PYTHONUTF8": "1"}
            process = subprocess.run(
                [sys.executable, "-m", "campus_traffic.workflows.run_and_publish",
                 str(config_file), str(map_data_dir) if map_data_dir is not None else "", str(result_file),
                 *(["--task-storage", str(task_dir)] if task_dir is not None else [])],
                cwd=source_root, env=environment, stderr=subprocess.PIPE,
                text=True, encoding="utf-8",
            )
            if process.returncode:
                raise RuntimeError(process.stderr.strip() or f"N01 执行失败：{process.returncode}")
            run = json.loads(result_file.read_text(encoding="utf-8"))
        run_id = run["run_id"]
        url = urlunsplit(base._replace(query=urlencode({"run": run_id}))) if map_data_dir is not None else None
        result = {"run_id": run_id, "map_url": url}
        snapshot_dir = Path(run["snapshot_dir"])
        if task_dir is not None:
            result["snapshot_dir"] = snapshot_dir.relative_to(task_dir).as_posix()
        return {"result": result, "snapshot_manifest": str(snapshot_dir / "snapshot.json")}
