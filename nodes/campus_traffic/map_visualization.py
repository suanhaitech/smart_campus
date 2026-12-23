import os
import subprocess
import sys
from pathlib import Path

from cgraph.library import DataPort, ExeNodeType


class MapVisualization(ExeNodeType):
    id = "campus_traffic.map_visualization"
    version = "2.0.0"
    display_name = "校园地图可视化"
    category = "result.visualization"
    description = "校验当前任务的完整配车快照，生成供平台结果页加载交互式校园地图的标识文件。"
    tags = ("campus-traffic", "map-visualization", "fleet-allocation")
    extensions = {"semantic_role": ["sink"], "physics_domains": ["general"]}
    inputs = (
        DataPort(
            name="snapshot_manifest", display_name="校园交通快照清单", dtype="file",
            semantic_type="campus_traffic_snapshot_manifest",
            description="连接校园车辆优化分配或原一体化节点输出的 snapshot.json。",
            extensions={"why_no_default": "需要指定一份配车计算结果。"},
        ),
        DataPort(
            name="storage", display_name="任务结果目录", dtype="file",
            semantic_type="task_output_directory",
            description="必填的可写任务目录，四节点流程由车辆分配节点传入，双节点流程由开始节点传入。",
            extensions={"why_no_default": "需要指定当前任务的快照与地图标识所在目录。"},
        ),
    )
    outputs = (
        DataPort(name="description_file", display_name="校园地图标识", dtype="file",
                 semantic_type="campus_map_description", description="任务根目录中的 description.json。"),
    )

    @staticmethod
    def run(*, snapshot_manifest=None, storage=None):
        if not storage:
            raise ValueError("缺少任务结果目录，请连接上游的存储端口")
        try:
            task_dir = Path(storage).resolve(strict=True)
            if not task_dir.is_dir():
                raise ValueError("需要目录路径")
        except (OSError, TypeError, ValueError) as error:
            raise ValueError(f"任务结果目录无效：{error}") from error

        if not snapshot_manifest:
            raise ValueError("缺少校园交通快照清单，请连接配车节点的快照清单输出")
        try:
            manifest = (task_dir / snapshot_manifest).resolve(strict=True)
            if manifest != task_dir / "snapshot.json" or not manifest.is_file():
                raise ValueError("需要当前任务根目录中的 snapshot.json 文件")
        except (OSError, TypeError, ValueError) as error:
            raise ValueError(f"校园交通快照清单无效：{error}") from error

        # The catalog host can load a different campus_traffic package; use this node's source tree.
        source = Path(__file__).resolve().parents[2] / "src"
        process = subprocess.run(
            [sys.executable, "-m", "campus_traffic.visualization.command_line",
             "register-task-map", "--task-dir", str(task_dir)],
            cwd=source, env={**os.environ, "PYTHONPATH": str(source), "PYTHONUTF8": "1"},
            stderr=subprocess.PIPE, text=True, encoding="utf-8",
        )
        if process.returncode:
            raise RuntimeError(process.stderr.strip() or f"校园地图可视化执行失败：{process.returncode}")
        return {"description_file": str(task_dir / "description.json")}
