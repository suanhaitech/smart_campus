from pathlib import Path

from cgraph.library import DataPort, ExeNodeType


class CourseTimetableExportNode(ExeNodeType):
    id = "course_scheduling.CourseTimetableExportNode"
    version = "1.0.0"
    display_name = "输出课表"
    description = "导出课程、教师和班级课表、任务回填及修复报告，返回教师课表 Excel 和 JSON 文件。"
    category = "optimization.result"
    tags = ("course scheduling", "excel", "json")
    extensions = {"semantic_role": ["sink"], "physics_domains": ["general"]}

    inputs = (
        DataPort(
            name="scheduling",
            display_name="排课模型",
            dtype="any",
            semantic_type="none",
            description="修复排课冲突节点传递的原 TimetableV3 对象。",
            extensions={"why_no_default": "需要本次求解使用的排课模型。"},
        ),
        DataPort(
            name="repair_result",
            display_name="修复结果",
            dtype="any",
            semantic_type="none",
            description="修复排课冲突节点输出的课次时间、冲突统计和修复失败明细。",
            extensions={"why_no_default": "课表和报告需要使用同一次修复的结果。"},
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
    def run(*, scheduling, repair_result, storage):
        if not storage:
            raise ValueError("缺少任务结果目录，请连接开始节点的存储端口")

        from src.campus_traffic.file_io import write_json

        output_dir = Path(storage).resolve()
        report_dir = output_dir / "report"
        day_s = repair_result["day"]
        start_slot_s = repair_result["start_slot"]
        timetable_file = scheduling.output_result_from_decoded(
            day_s, start_slot_s, out_dir=output_dir, write_json=True
        )
        scheduling.export_failure_report(repair_result["failure_report"], out_dir=report_dir)
        scheduling.output_reports_from_decoded(day_s, start_slot_s, repair_result, out_dir=report_dir)
        write_json(output_dir / "description.json", {"type": "teacher-course"})
        return {
            "timetable_file": timetable_file,
            "timetable_json": str(Path(timetable_file).with_suffix(".json")),
        }
