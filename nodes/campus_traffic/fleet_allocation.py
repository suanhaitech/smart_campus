from pathlib import Path
from runpy import run_path

from cgraph.library import DataPort, ExeNodeType


class FleetAllocation(ExeNodeType):
    id = "campus_traffic.fleet_allocation"
    version = "1.0.0"
    display_name = "校园车辆优化分配"
    category = "optimization.result"
    tags = ("campus-traffic", "fleet-allocation", "genetic-algorithm", "v6")
    extensions = {"semantic_role": ["solver"], "physics_domains": ["general"]}
    description = "按直达线路均分需求，执行 V6 配车和跨阶段校验，发布完整地图快照。"
    inputs = (
        DataPort(
            name="demand_manifest",
            display_name="需求清单",
            dtype="file",
            semantic_type="campus_traffic_demand_manifest",
            description="当前运行的阶段清单，关联已校验的数据文件。",
            extensions={"why_no_default": "必须连接本次运行的上游清单。"},
        ),
    )
    outputs = (
        DataPort(
            name="snapshot_manifest",
            display_name="校园交通快照清单",
            dtype="file",
            semantic_type="campus_traffic_snapshot_manifest",
            description="本次完成运行的 snapshot.json，可连到校园地图可视化节点。",
        ),
        DataPort(
            name="storage",
            display_name="任务结果目录",
            dtype="file",
            semantic_type="task_output_directory",
            description="本次运行独占的任务根目录。",
            extensions={"why_no_default": "按任务隔离中间文件和最终快照。"},
        ),
    )

    @staticmethod
    def run(**inputs):
        # Load this checkout even when the host has imported a different campus_traffic.
        runner = Path(__file__).resolve().parents[2] / "src/campus_traffic/workflows/node_runner.py"
        return run_path(str(runner))["run_worker"]("fleet_allocation", inputs, __package__)
