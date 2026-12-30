import sys
from pathlib import Path

from cgraph.library import DataPort, ExeNodeType


class CourseProblemBuildNode(ExeNodeType):
    id = "course_scheduling.CourseProblemBuildNode"
    version = "1.0.0"
    display_name = "构建排课问题"
    description = "使用读取节点的输出构建排课约束和模型参数。"
    category = "optimization.algorithm"
    tags = ("course scheduling", "problem building")

    inputs = (
        DataPort(
            name="course_data",
            display_name="排课数据",
            dtype="any",
            semantic_type="none",
            description="CourseDataLoadNode 输出的排课数据。",
            extensions={"why_no_default": "必须接收读取节点提供的排课数据。"},
        ),
    )

    outputs = (
        DataPort(
            name="options",
            display_name="排课模型参数",
            dtype="any",
            semantic_type="none",
            description="供算法排课节点使用的 TimetableOptions 对象。",
        ),
    )

    extensions = {
        "semantic_role": "compute",
        "physics_domains": "general",
        "constraints": {},
    }

    @staticmethod
    def run(course_data: dict[str, object]):
        """使用 CourseDataLoadNode 的输出构建 TimetableOptions。"""
        project_root = str(Path(__file__).resolve().parents[2])
        if project_root not in sys.path:
            sys.path.insert(0, project_root)

        from fealpy.backend import backend_manager as bm

        from src.course_scheduling.dataset_builder import DatasetBuilder
        from src.course_scheduling.timetable_options import TimetableOptions
        from src.course_scheduling.week_constraint_builder import WeekConstraintBuilder

        templates = course_data["templates"]
        config = course_data["config"]
        course_constraints = WeekConstraintBuilder(templates, config).build()
        problem = DatasetBuilder(
            templates,
            config,
            course_data["training_blocks"],
            course_constraints=course_constraints,
            semester_task_df=course_data["semester_task_df"],
            teacher_task_df=course_data["teacher_task_df"],
            class_info_df=course_data["class_info_df"],
            class_student_df=course_data["class_student_df"],
            dormitory_distance_df=course_data["distance_df"],
            room_info_df=course_data["room_info_df"],
            teacher_task_file=course_data["teacher_task_path"],
        ).build()

        options = TimetableOptions(
            templates=templates,
            problem=problem,
            weeks=config.weeks,
            days_per_week=config.days_per_week,
            slots_per_day=config.slots_per_day,
            # 排课模型使用从 0 开始的周索引。
            start_week=problem.unit_start_week - 1,
            end_week=problem.unit_end_week - 1,
            session_start_week=problem.session_start_week - 1,
            session_end_week=problem.session_end_week - 1,
            num_classes=problem.unit_class.shape[1],
            num_teachers=problem.unit_teacher.shape[1],
            num_rooms=problem.num_rooms,
            room_metadata=problem.room_metadata,
            unit_class=problem.unit_class,
            unit_duration=bm.array([d[0] for d in problem.unit_session_durations]),
            spw=problem.unit_sessions_per_week,
            session_of_block=problem.session_of_block,
            session_teacher=problem.session_teacher,
            session_class=problem.session_class,
            session_rooms=problem.session_rooms,
            session_duration=problem.session_duration,
            session_spw=problem.session_spw,
            session_order=problem.session_order,
            session_has_order=problem.session_has_order,
            session_types=problem.session_types,
            session_repeat_group=problem.session_repeat_group,
            session_repeat_index=problem.session_repeat_index,
            session_repeat_count=problem.session_repeat_count,
            session_student_count=problem.session_student_count,
            session_blocked_week_mask=problem.session_blocked_week_mask,
            fixed_courses=course_data["fixed_courses"],
            forbidden_time=problem.forbidden_time,
            preferred_time=problem.preferred_time,
            global_forbidden_time=problem.global_forbidden_time,
            w_conflict=100000,
            w_room_capacity_conflict=10,
            w_teacher_conflict=10,
            w_class_conflict=10,
            w_forbidden=50,
            w_preferred=50,
        )

        return {"options": options}