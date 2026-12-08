import os
import subprocess
import sys
from pathlib import Path

from cgraph.library import DataPort, ExeNodeType


# The node catalog can be loaded before the scene's application package is available.
WINDOW_STARTS = ("07:30", "09:40", "11:50", "14:00", "16:10", "18:20", "19:00", "21:10")


class MapVisualization(ExeNodeType):
    id = "campus_traffic.map_visualization"
    version = "1.0.0"
    display_name = "校园地图可视化"
    category = "result.visualization"
    description = "读取所选时段的配车快照，使用 Matplotlib 绘制校园道路、所选线路和站点，输出一张 PNG。"
    tags = ("campus-traffic", "map-visualization", "fleet-allocation", "png")
    extensions = {"semantic_role": ["sink"], "physics_domains": ["general"]}
    inputs = (
        DataPort(
            name="snapshot_manifest", display_name="校园交通快照清单", dtype="file",
            semantic_type="campus_traffic_snapshot_manifest",
            description="连接校园交通分析与车辆配置节点输出的 snapshot.json。",
            extensions={"why_no_default": "需要指定一份配车计算结果。"},
        ),
        DataPort(
            name="storage", display_name="任务结果目录", dtype="file",
            semantic_type="task_output_directory",
            description="必填的可写任务目录，连接开始节点的存储端口。",
            extensions={"why_no_default": "需要指定地图图片保存位置。"},
        ),
        DataPort(name="week", display_name="教学周", dtype="int", semantic_type="academic_week",
                 default=1, minimum=1, maximum=18, description="要展示的教学周，取值为 1–18，默认为第 1 周。"),
        DataPort(name="day_of_week", display_name="星期", dtype="int", semantic_type="weekday_number",
                 default=1, minimum=1, maximum=5, description="1 至 5 依次对应周一至周五，默认周一。"),
        DataPort(name="window_start", display_name="时段开始时间", dtype="menu", semantic_type="service_window_start_time",
                 default="07:30", items=list(WINDOW_STARTS),
                 description="各选项是一个服务窗口的开始时间，格式为 HH:mm，默认 07:30。"),
        DataPort(name="line", display_name="线路", dtype="menu", semantic_type="shuttle_route_selector",
                 default="all", items=["all", "1", "2", "3"],
                 description="默认 all 显示全部线路。1、2、3 分别只显示对应线路及其服务站点。"),
    )
    outputs = (
        DataPort(name="map_image", display_name="校园配车地图", dtype="file", semantic_type="campus_map_png",
                 description="任务结果目录中的 campus-map.png。"),
    )

    @staticmethod
    def run(*, snapshot_manifest=None, storage=None, week=1, day_of_week=1, window_start="07:30", line="all"):
        if not storage:
            raise ValueError("缺少任务结果目录，请连接开始节点的存储端口")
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
            if manifest.name != "snapshot.json" or not manifest.is_file():
                raise ValueError("需要配车节点输出的 snapshot.json 文件")
        except (OSError, TypeError, ValueError) as error:
            raise ValueError(f"校园交通快照清单无效：{error}") from error

        destination = task_dir / "campus-map.png"
        source = Path(__file__).resolve().parents[2] / "src"
        process = subprocess.run(
            [sys.executable, "-m", "campus_traffic.visualization.render_map_preview", str(manifest.parent),
             str(destination), "--week", str(week), "--day-of-week", str(day_of_week),
             "--window-start", str(window_start), "--line", str(line), "--write-description"],
            cwd=source, env={**os.environ, "PYTHONPATH": str(source), "PYTHONUTF8": "1"},
            stderr=subprocess.PIPE, text=True, encoding="utf-8",
        )
        if process.returncode:
            raise RuntimeError(process.stderr.strip() or f"N02 执行失败：{process.returncode}")
        return {"map_image": str(destination)}
