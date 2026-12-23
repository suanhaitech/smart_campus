from pathlib import Path
from runpy import run_path

from cgraph.library import DataPort, ExeNodeType


class DemandPrediction(ExeNodeType):
    id = "campus_traffic.demand_prediction"
    version = "1.0.0"
    display_name = "校园乘车需求预测"
    category = "result.metric"
    tags = ("campus-traffic", "boarding-demand", "station", "s2")
    extensions = {"semantic_role": ["compute"], "physics_domains": ["general"]}
    description = "读取预处理清单，按 S2 情景估计起讫点和站点需求。"
    inputs = (
        DataPort(
            name="preprocessing_manifest",
            display_name="预处理清单",
            dtype="file",
            semantic_type="campus_traffic_preprocessing_manifest",
            description="当前运行的阶段清单，关联已校验的数据文件。",
            extensions={"why_no_default": "必须连接本次运行的上游清单。"},
        ),
    )
    outputs = (
        DataPort(
            name="demand_manifest",
            display_name="需求清单",
            dtype="file",
            semantic_type="campus_traffic_demand_manifest",
            description="当前运行的阶段清单，关联已校验的数据文件。",
            extensions={"why_no_default": "必须连接本次运行的上游清单。"},
        ),
    )

    @staticmethod
    def run(**inputs):
        # Load this checkout even when the host has imported a different campus_traffic.
        runner = Path(__file__).resolve().parents[2] / "src/campus_traffic/workflows/node_runner.py"
        return run_path(str(runner))["run_worker"]("demand_prediction", inputs, __package__)
