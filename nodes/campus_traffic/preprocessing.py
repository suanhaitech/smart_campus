from pathlib import Path
from runpy import run_path

from cgraph.library import DataPort, ExeNodeType


class Preprocessing(ExeNodeType):
    id = "campus_traffic.preprocessing"
    version = "1.0.0"
    display_name = "校园交通数据预处理"
    category = "dataio.convert"
    tags = ("campus-traffic", "workbook", "class-timeline", "od-flow")
    extensions = {"semantic_role": ["source"], "physics_domains": ["general"]}
    description = "校验七份工作簿，按行政班人数生成空间、课程和出行数据。"
    inputs = (
        DataPort(
            name="course_schedule",
            display_name="排课数据",
            dtype="file",
            semantic_type="course_schedule",
            description="必填工作簿。提供主修课表，默认第2至18周工作日、第1至11节。地点可直接填标准楼栋名称。",
            extensions={"why_no_default": "缺少课表就无法生成教学活动。"},
        ),
        DataPort(
            name="student_data",
            display_name="学生及住宿数据",
            dtype="file",
            semantic_type="student_data",
            description="必填工作簿。从 sheet1 按班级和楼栋名称统计行政班人数及住宿分布，学号仅用于查重。",
            extensions={"why_no_default": "缺少住宿分布就无法估计宿舍起讫需求。"},
        ),
        DataPort(
            name="locations",
            display_name="校园地点数据",
            dtype="file",
            semantic_type="locations",
            description="必填工作簿。提供教学楼、宿舍和食堂等地点标识和坐标。",
            extensions={"why_no_default": "缺少地点数据就无法定位活动起讫点。"},
        ),
        DataPort(
            name="road_nodes",
            display_name="道路节点数据",
            dtype="file",
            semantic_type="road_nodes",
            description="必填工作簿。提供道路节点标识和坐标。",
            extensions={"why_no_default": "缺少节点就无法定位路段端点。"},
        ),
        DataPort(
            name="road_edges",
            display_name="道路边数据",
            dtype="file",
            semantic_type="road_edges",
            description="必填工作簿。提供路段及其端点连接关系。",
            extensions={"why_no_default": "缺少道路边就无法解析线路路径和距离。"},
        ),
        DataPort(
            name="xiaobai_stops",
            display_name="小白站点数据",
            dtype="file",
            semantic_type="xiaobai_stops",
            description="必填工作簿。提供站点标识、坐标及服务建筑关联。",
            extensions={"why_no_default": "缺少站点就无法将活动需求关联至乘车站点。"},
        ),
        DataPort(
            name="route_table",
            display_name="小白固定线路数据",
            dtype="file",
            semantic_type="route_table",
            description="必填工作簿。从 Sheet1 读取三条线路的站点和道路边序列。",
            extensions={"why_no_default": "缺少线路序列就无法分配直达需求和车辆。"},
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
    outputs = (
        DataPort(
            name="preprocessing_manifest",
            display_name="预处理清单",
            dtype="file",
            semantic_type="campus_traffic_preprocessing_manifest",
            description="当前运行的阶段清单，关联已校验的数据文件。",
            extensions={"why_no_default": "必须连接本次运行的上游清单。"},
        ),
    )

    @staticmethod
    def run(**inputs):
        # Load this checkout even when the host has imported a different campus_traffic.
        runner = Path(__file__).resolve().parents[2] / "src/campus_traffic/workflows/node_runner.py"
        return run_path(str(runner))["run_worker"]("preprocessing", inputs, __package__)
