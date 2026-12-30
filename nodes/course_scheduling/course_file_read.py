import json
import sys
from pathlib import Path

from cgraph.library import DataPort, ExeNodeType


class CourseFileReadNode(ExeNodeType):
    id = "course_scheduling.CourseFileReadNode"
    version = "1.0.0"
    display_name = "读取排课文件"
    description = "读取排课业务表格和校历，生成标准化课程数据并通过 load 传递。"
    category = "optimization.algorithm"
    tags = ("course scheduling", "file reading")

    inputs = tuple(
        DataPort(
            name=name,
            display_name=label,
            dtype="file",
            semantic_type="none",
            description=f"上传{label}文件。",
            extensions={"why_no_default": "必须提供本次排课使用的文件。"},
        )
        for name, label in (
            ("teacher_task_path", "教师任务落实"),
            ("semester_task_path", "学期任务落实"),
            ("class_student_map_path", "教学班学生构成情况中间表"),
            ("priority_courses_path", "先行排课课程"),
            ("dormitory_distance_path", "宿舍区到教学区距离表"),
            ("room_info_path", "教室信息表"),
            ("class_info_path", "班级信息表"),
            ("calendar_path", "校历 JSON"),
        )
    )

    outputs = (
        DataPort(
            name="load",
            display_name="已读取的排课文件数据",
            dtype="any",
            semantic_type="none",
            description="包含业务表格、校历和标准化课程表 canonical_df 的 SchoolCourseLoader 对象。",
        ),
    )

    extensions = {
        "semantic_role": "compute",
        "physics_domains": "general",
        "constraints": {},
    }

    @staticmethod
    def run(
        teacher_task_path: str,
        semester_task_path: str,
        class_student_map_path: str,
        priority_courses_path: str,
        dormitory_distance_path: str,
        room_info_path: str,
        class_info_path: str,
        calendar_path: str,
    ):
        """读取业务表格和校历，通过 load 端口输出加载器。"""
        project_root = str(Path(__file__).resolve().parents[2])
        if project_root not in sys.path:
            sys.path.insert(0, project_root)

        from src.course_scheduling.school_course_loader import SchoolCourseLoader

        with open(calendar_path, encoding="utf-8") as calendar_file:
            calendar = json.load(calendar_file)

        loader = SchoolCourseLoader(
            str(Path(teacher_task_path).absolute()),
            semester_task_path,
            class_student_map_path,
            priority_courses_path,
            dormitory_distance_path,
            room_info_path,
            class_info_path,
            calendar,
        )

        loader.load()
        course_groups = loader.parse_course_groups()
        parsed_groups = loader.parse_course_components(course_groups)
        ordered_units = loader.build_ordered_course_units(parsed_groups)
        loader.canonical_df = loader.build_canonical_dataframe(ordered_units)

        return {"load": loader}
