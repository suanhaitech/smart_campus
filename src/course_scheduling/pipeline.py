"""智慧校园分步节点与批处理入口共用的 APS 排课流程。"""

from numbers import Integral
from pathlib import Path

from fealpy.backend import backend_manager as bm
from fealpy.opt import initialize, opt_alg_options

from .course_data_loader import CourseDataLoader
from .dataset_builder import DatasetBuilder
from .kangaroo_escape_opt import HybridCrossoverKangarooEscapeOpt
from .priority_course_builder import PriorityCourseBuilder
from .timetable_config import TimetableConfig
from .timetable_options import TimetableOptions
from .timetable_v3 import TimetableV3
from .week_constraint_builder import WeekConstraintBuilder


def prepare_course_data(
    load, dataset_path="",
    weeks=16, include_preferences=False, *, days_per_week=5, slots_per_day=10,
    global_forbidden=None,
):
    """节点复用上游生成的课程表，批处理也可传入数据集或直接读取业务表。"""
    if weeks < 1:
        raise ValueError("教学周数必须为正整数")
    fixed_courses, training_blocks = PriorityCourseBuilder(
        load.priority_courses_df,
        load.class_info_df,
    ).build()
    config = TimetableConfig(
        weeks=weeks,
        days_per_week=days_per_week,
        slots_per_day=slots_per_day,
        global_forbidden=[(1, 6), (1, 7)] if global_forbidden is None else global_forbidden,
    )

    if dataset_path:
        source = Path(dataset_path).expanduser()
        if not source.is_file() and source.parent == Path("."):
            source = Path(__file__).with_name(source.name)
    elif load.canonical_df is not None:
        source = load.canonical_df
    else:
        groups = load.parse_course_groups()
        components = load.parse_course_components(groups)
        source = load.build_canonical_dataframe(load.build_ordered_course_units(components))
    templates = CourseDataLoader(source).load()
    return {
        "include_preferences": include_preferences,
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


def build_options(course_data):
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

    return TimetableOptions(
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
        include_preferences=course_data.get("include_preferences", False),
        w_conflict=100000,
        w_room_capacity_conflict=10,
        w_teacher_conflict=10,
        w_class_conflict=10,
        w_forbidden=50,
        w_preferred=50,
    )


def solve(options, population_size, max_iterations):
    if not isinstance(population_size, Integral) or population_size < 50 or population_size % 2:
        raise ValueError("population_size 必须是至少为 50 的偶数。")
    if isinstance(max_iterations, bool) or not isinstance(max_iterations, Integral) or max_iterations < 1:
        raise ValueError("max_iterations 必须是正整数。")
    scheduling = TimetableV3(options)
    lb, ub = scheduling.get_bounds()
    dimension = options.problem.n_course
    initial_population = initialize(population_size, dimension, ub, lb)
    optimizer_options = opt_alg_options(
        initial_population,
        scheduling.evaluate,
        (lb, ub),
        population_size,
        MaxIters=max_iterations,
    )
    optimizer = HybridCrossoverKangarooEscapeOpt(optimizer_options)
    optimizer.run()

    # 保留优化器的编码和对应适应度。导出节点从模型读取修复后的课次。
    scheduling.repair(optimizer.gbest)
    return optimizer.gbest, optimizer.gbest_f, scheduling
