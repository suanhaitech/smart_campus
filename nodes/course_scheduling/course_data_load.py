import sys
from pathlib import Path

from cgraph.library import DataPort, ExeNodeType


DEFAULT_DATASET_NAME = "report_test_dataset.xlsx"


class CourseDataLoadNode(ExeNodeType):
    id = "course_scheduling.CourseDataLoadNode"
    version = "1.0.0"
    display_name = "准备排课数据"
    description = "根据已读取的业务数据和课程数据集整理构建排课问题所需的数据。"
    category = "optimization.algorithm"
    tags = ("course scheduling", "data loading")

    inputs = (
        DataPort(
            name="load",
            display_name="已读取的排课文件数据",
            dtype="any",
            semantic_type="none",
            description="CourseFileReadNode 输出的 SchoolCourseLoader 对象。",
            extensions={"why_no_default": "必须接收文件读取节点的 load 输出。"},
        ),
        DataPort(
            name="dataset_path",
            display_name="课程数据集",
            dtype="string",
            default=DEFAULT_DATASET_NAME,
            semantic_type="none",
            description="课程数据集的文件路径，默认使用仓库自带的数据集。",
        ),
    )

    outputs = (
        DataPort(
            name="course_data",
            display_name="排课数据",
            dtype="any",
            semantic_type="none",
            description="供数据构建节点使用的表格、课程模板和排课配置。",
        ),
    )

    extensions = {
        "semantic_role": "compute",
        "physics_domains": "general",
        "constraints": {},
    }

    @staticmethod
    def run(load, dataset_path: str = DEFAULT_DATASET_NAME) -> dict[str, dict[str, object]]:
        """用已加载的业务表格和课程数据集准备 course_data。"""
        project_root = str(Path(__file__).resolve().parents[2])
        if project_root not in sys.path:
            sys.path.insert(0, project_root)

        from src.course_scheduling.course_data_loader import CourseDataLoader
        from src.course_scheduling.priority_course_builder import PriorityCourseBuilder
        from src.course_scheduling.timetable_config import TimetableConfig

        fixed_courses, training_blocks = PriorityCourseBuilder(
            load.priority_courses_df,
            load.class_info_df,
        ).build()
        config = TimetableConfig(
            weeks=18,
            days_per_week=5,
            slots_per_day=10,
            global_forbidden=[(1, 6), (1, 7)],
        )
        if dataset_path == DEFAULT_DATASET_NAME:
            dataset_path = str(Path(project_root) / "src" / "course_scheduling" / dataset_path)
        templates = CourseDataLoader(dataset_path).load()

        data = {
            "teacher_task_path": load.teacher_task_path,
            "teacher_task_df": load.teacher_task_df,
            "semester_task_df": load.semester_task_df,
            "class_student_df": load.class_student_df,
            "distance_df": load.distance_df,
            "room_info_df": load.room_info_df,
            "class_info_df": load.class_info_df,
            "fixed_courses": fixed_courses,
            "training_blocks": training_blocks,
            "config": config,
            "templates": templates,
        }

        return {"course_data": data}
