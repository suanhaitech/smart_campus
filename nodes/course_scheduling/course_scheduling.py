from cgraph.library import DataPort, ExeNodeType

class CourseSchedulingNode(ExeNodeType):

    id = "course_scheduling.CourseSchedulingNode"
    version = "1.0.0"

    display_name = "排课问题"

    description = (
        "利用元启发式算法排课"
    )

    category = "optimization.algorithm"

    tags = (
        "optimization",
        "course scheduling",
        "metaheuristic",
    )

    inputs = (
        DataPort(
            name="教师任务落实",
            display_name="教师任务落实",
            dtype="string",
            semantic_type="none",
            description=(
                "教师任务落实"
            ),
            extensions={
                "why_no_default": "必须提供具体的课程信息，无法生成通用默认值。"
            },
        ),

        DataPort(
            name="学期任务落实",
            display_name="学期任务落实",
            dtype="string",
            semantic_type="none",
            description=(
                "学期任务落实"
            ),
            extensions={
                "why_no_default": "必须提供具体的课程信息，无法生成通用默认值。"
            },
        ),

        DataPort(
            name="教学班学生构成情况中间表2",
            display_name="教学班学生构成情况中间表2",
            dtype="string",
            semantic_type="none",
            description=(
                "教学班学生构成情况中间表2"
            ),
            extensions={
                "why_no_default": "必须提供具体的课程信息，无法生成通用默认值。"
            },
        ),

        DataPort(
            name="先行排课课程",
            display_name="先行排课课程",
            dtype="string",
            semantic_type="none",
            description=(
                "先行排课课程"
            ),
            extensions={
                "why_no_default": "必须提供具体的课程信息，无法生成通用默认值。"
            },
        ),

        DataPort(
            name="宿舍区到教学区距离表",
            display_name="宿舍区到教学区距离表",
            dtype="string",
            semantic_type="none",
            description=(
                "宿舍区到教学区距离表"
            ),
            extensions={
                "why_no_default": "必须提供具体的课程信息，无法生成通用默认值。"
            },
        ),

        DataPort(
            name="教室信息表",
            display_name="教室信息表",
            dtype="string",
            semantic_type="none",
            description=(
                "教室信息表"
            ),
            extensions={
                "why_no_default": "必须提供具体的课程信息，无法生成通用默认值。"
            },
        ),

        DataPort(
            name="班级信息表",
            display_name="班级信息表",
            dtype="string",
            semantic_type="none",
            description=(
                "班级信息表"
            ),
            extensions={
                "why_no_default": "必须提供具体的课程信息，无法生成通用默认值。"
            },
        ),

        DataPort(
            name="Calendar",
            display_name="Calendar",
            dtype="string",
            semantic_type="none",
            description=(
                "Calendar"
            ),
            extensions={
                "why_no_default": "必须提供具体的课程信息，无法生成通用默认值。"
            },
        ),

        DataPort(
            name="dataset",
            display_name="dataset",
            dtype="string",
            semantic_type="none",
            description=(
                "dataset"
            ),
            extensions={
                "why_no_default": "必须提供具体的课程信息，无法生成通用默认值。"
            },
        ),
    )

    outputs = (
        DataPort(
            name="optimal_sol",
            semantic_type="float",
            display_name="最优解",
            dtype="tensor",
            description="最优解",
        ),

        DataPort(
            name="optimal_val",
            semantic_type="float",
            display_name="最优适应度值",
            dtype="float",
            description="最优适应度值",
        ),
    )

    extensions = {
        "semantic_role": "compute",
        "physics_domains": "general",
        "constraints": {},
    }

    @staticmethod
    def run(
        teacher_task_path,
        semester_task_path,
        class_student_map_path,
        priority_courses_path,
        dormitory_distance_path,
        room_info_path,
        class_info_path,
        calendar_data,
        dataset
    ):
        
        import json
        import sys
        from pathlib import Path
        from fealpy.backend import backend_manager as bm
        from fealpy.opt import opt_alg_options, initialize, HybridCrossoverKangarooEscapeOpt

        # 直接运行 nodes 下的文件时，也能找到项目根目录中的 src。
        project_root = str(Path(__file__).resolve().parents[1])
        if project_root not in sys.path:
            sys.path.insert(0, project_root)

        from src.school_course_loader import SchoolCourseLoader
        from src.priority_course_builder import PriorityCourseBuilder
        from src.timetable_config import TimetableConfig
        from src.course_data_loader import CourseDataLoader
        from src.week_constraint_builder import WeekConstraintBuilder
        from src.dataset_builder import DatasetBuilder
        from src.timetable_options import TimetableOptions
        from src.timetable_v3 import TimetableV3

        with open(calendar_data, "r", encoding="utf-8") as f:
            calendar_data = json.load(f)

        loader = SchoolCourseLoader(
            teacher_task_path,
            semester_task_path,
            class_student_map_path,
            priority_courses_path,
            dormitory_distance_path,
            room_info_path,
            class_info_path,
            calendar_data
        )

        loader.load()

        teacher_task_df = loader.teacher_task_df
        semester_task_df = loader.semester_task_df
        class_student_df = loader.class_student_df
        priority_courses_df = loader.priority_courses_df
        distance_df = loader.distance_df
        room_info_df = loader.room_info_df
        class_info_df = loader.class_info_df
        calendar = loader.calendar_data
        course_groups = loader.parse_course_groups()

        parsed_groups = loader.parse_course_components(course_groups)

        ordered_units = loader.build_ordered_course_units(
            parsed_groups
        )
        print(f"恢复课程组数量: {len(course_groups)}")

        priority_builder = PriorityCourseBuilder(
            priority_courses_df,
            class_info_df
        )
        fixed_courses, training_blocks = \
            priority_builder.build()

        weeks = 18         # 最大周数
        days_per_week = 5  # 每周天数
        slots_per_day = 10 # 每天时段数
        global_forbidden = [
            (1,6),(1,7)  # 周二下午(1,4),(1,5),
        ]

        config = TimetableConfig(
            weeks=weeks,
            days_per_week=days_per_week,
            slots_per_day=slots_per_day,
            global_forbidden=global_forbidden
        )

        print("读取数据")

        templates = CourseDataLoader(dataset).load()

        course_constraints = WeekConstraintBuilder(templates, config).build()

        problem = DatasetBuilder(
            templates, 
            config,
            training_blocks,
            course_constraints=course_constraints,
            semester_task_df=loader.semester_task_df,
            teacher_task_df=loader.teacher_task_df,
            class_info_df=loader.class_info_df,
            class_student_df=loader.class_student_df,
            dormitory_distance_df=loader.distance_df,
            room_info_df=loader.room_info_df, 
            teacher_task_file=loader.teacher_task_path
        ).build()

        # ---------- block-level ----------
        start_week = problem.unit_start_week - 1 # 开始周
        end_week = problem.unit_end_week - 1 # 结束周
        room_metadata = problem.room_metadata
        unit_class = problem.unit_class # 课程班级关系
        spw = problem.unit_sessions_per_week
        unit_duration = bm.array([
            d[0] for d in problem.unit_session_durations
        ])

        num_units = problem.n_course
        num_classes = unit_class.shape[1] # 班级数量
        num_teachers = problem.unit_teacher.shape[1] # 教师数量
        num_rooms = problem.num_rooms # 教室数量

        # ---------- session-level ----------
        session_of_block = problem.session_of_block

        session_teacher = problem.session_teacher
        session_class   = problem.session_class
        session_rooms   = problem.session_rooms

        session_start_week = problem.session_start_week - 1
        session_end_week   = problem.session_end_week - 1

        session_duration = problem.session_duration

        session_spw = problem.session_spw
        session_order = problem.session_order
        session_has_order = problem.session_has_order
        session_types = problem.session_types

        session_repeat_group=problem.session_repeat_group
        session_repeat_index=problem.session_repeat_index
        session_repeat_count=problem.session_repeat_count
        session_student_count=problem.session_student_count
        session_blocked_week_mask=problem.session_blocked_week_mask
        # course_teacher = problem.course_teacher # 课程教师关系
        # course_room = problem.course_room # 课程教室类型关系

        forbidden_time = problem.forbidden_time
        preferred_time = problem.preferred_time
        global_forbidden_time = problem.global_forbidden_time

        print(num_units)
        print(session_of_block.shape)

        print("教室数量：", num_rooms)

        # 定义冲突系数
        w_conflict = 100000
        w_room_capacity_conflict = 10  # 教室冲突
        w_teacher_conflict = 10  # 教师冲突
        w_class_conflict = 10  # 班级冲突
        w_forbidden = 50
        w_preferred = 50

        options = TimetableOptions(
            templates=templates,

            # ---------- block ----------
            start_week=start_week,
            end_week=end_week,

            weeks=weeks,
            days_per_week=days_per_week,
            slots_per_day=slots_per_day,

            num_classes=num_classes,
            num_teachers=num_teachers,
            num_rooms=num_rooms,
            room_metadata=room_metadata,
            unit_class=unit_class,
            unit_duration=unit_duration,
            problem=problem,

            # ---------- session ----------
            session_of_block=session_of_block,
            session_teacher=session_teacher,
            session_class=session_class,
            session_rooms=session_rooms,
            session_start_week=session_start_week,
            session_end_week=session_end_week,
            session_duration=session_duration,
            session_spw=session_spw,
            session_order=session_order,
            session_has_order=session_has_order,
            session_types=session_types,
            session_repeat_group=session_repeat_group,
            session_repeat_index=session_repeat_index,
            session_repeat_count=session_repeat_count,
            session_student_count=session_student_count,
            session_blocked_week_mask=session_blocked_week_mask,
            fixed_courses=fixed_courses,

            # ---------- 其他 ----------
            spw=spw,

            forbidden_time=forbidden_time,
            preferred_time=preferred_time,
            global_forbidden_time=global_forbidden_time,

            w_conflict=w_conflict,
            w_room_capacity_conflict=w_room_capacity_conflict,
            w_teacher_conflict=w_teacher_conflict,
            w_class_conflict=w_class_conflict,
            w_forbidden=w_forbidden,
            w_preferred=w_preferred
        )

        scheduling = TimetableV3(options)

        evaluate = lambda x: scheduling.evaluate(x)

        lb, ub = scheduling.get_bounds()

        dim = num_units 
        NP = 100
        MaxIT = 1000
        x0 = initialize(NP, dim, ub, lb)
        print("开始排课")
        option = opt_alg_options(x0, evaluate, (lb, ub), NP, MaxIters=MaxIT)
        optimizer = HybridCrossoverKangarooEscapeOpt(option)
        optimizer.run()

        print("fitness:", optimizer.gbest_f)


        return optimizer.gbest, optimizer.gbest_f


        
if __name__ == "__main__":
    import cgraph
    from pathlib import Path

    data_dir = Path(__file__).resolve().parents[1] / "src"

    course_scheduling = CourseSchedulingNode.construct()

    course_scheduling.subs(
        str(data_dir / "教师任务落实.xlsx"),
        str(data_dir / "学期任务落实.xlsx"),
        str(data_dir / "教学班学生构成情况中间表2.csv"),
        str(data_dir / "先行排课课程.xlsx"),
        str(data_dir / "宿舍区到教学区距离表.xlsx"),
        str(data_dir / "教室信息表.xlsx"),
        str(data_dir / "班级信息表.xlsx"),
        str(data_dir / "Calendar.json"),
        str(data_dir / "report_test_dataset.xlsx"),
    )

    graph = cgraph.graph(
        [course_scheduling],
        outputs={
            "optimal_sol": course_scheduling["optimal_sol"],
            "optimal_val": course_scheduling["optimal_val"]
        }
    )

    func = graph.lambdify()

    result = func()

    print(result)
