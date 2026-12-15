from pathlib import Path

from cgraph.library import DataPort, ExeNodeType


class CourseTimetableExportNode(ExeNodeType):
    id = "course_scheduling.CourseTimetableExportNode"
    version = "1.0.0"
    display_name = "输出课表"
    description = "将最佳排课解导出为教师课表 Excel 和 JSON 文件。"
    category = "optimization.result"
    tags = ("course scheduling", "excel", "json")
    extensions = {"semantic_role": ["sink"], "physics_domains": ["general"]}

    inputs = (
        DataPort(
            name="scheduling",
            display_name="排课模型",
            dtype="any",
            semantic_type="none",
            description="执行排课算法节点输出的 TimetableV3 对象。",
            extensions={"why_no_default": "需要本次求解使用的排课模型。"},
        ),
        DataPort(
            name="optimal_sol",
            display_name="最优解",
            dtype="tensor",
            semantic_type="float",
            description="执行排课算法节点输出的最佳排课解。",
            extensions={"why_no_default": "需要本次求解得到的最佳排课解。"},
        ),
        DataPort(
            name="storage",
            display_name="任务结果目录",
            dtype="file",
            semantic_type="task_output_directory",
            description="保存课表的目录。平台运行时连接开始节点的存储端口。",
            extensions={"why_no_default": "需要指定课表保存位置。"},
        ),
    )
    outputs = (
        DataPort(
            name="timetable_file",
            display_name="教师课表",
            dtype="file",
            semantic_type="course_timetable_xlsx",
            description="任务结果目录中 teacher_course_table.xlsx 的绝对路径。",
        ),
        DataPort(
            name="timetable_json",
            display_name="教师课表 JSON",
            dtype="file",
            semantic_type="course_timetable_json",
            description="任务结果目录中 teacher_course_table.json 的绝对路径，供前端读取课表数据。",
        ),
    )

    @staticmethod
    def run(*, scheduling, optimal_sol, storage):
        if not storage:
            raise ValueError("缺少任务结果目录，请连接开始节点的存储端口")

        from src.campus_traffic.file_io import write_json

        output_dir = Path(storage).resolve()
        timetable_file = scheduling.output_result(optimal_sol, out_dir=output_dir, write_json=True)
        write_json(output_dir / "description.json", {"type": "teacher-course"})
        return {
            "timetable_file": timetable_file,
            "timetable_json": str(Path(timetable_file).with_suffix(".json")),
        }
