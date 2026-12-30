import pandas as pd
from fealpy.backend import backend_manager as bm
from collections import defaultdict
from typing import List
from pathlib import Path
from src.course_scheduling.course_template import CourseTemplate
from src.course_scheduling.timetable_config import TimetableConfig
from src.course_scheduling.timetable_problem import TimetableProblem
from src.course_scheduling.course_graph_builder import CourseGraphBuilder
from src.course_scheduling.week_scheduler import WeekScheduler
from src.course_scheduling.course_unit_builder import CourseUnitBuilder
from src.course_scheduling.unit_tensor_builder import UnitTensorBuilder
from src.course_scheduling.session_tensor_builder import SessionTensorBuilder
from src.course_scheduling.session_room_lower_bound_analyzer import SessionRoomLowerBoundAnalyzer

class DatasetBuilder:
    
    SLOT_UNIT = 1

    def __init__(
            self, 
            templates: List[CourseTemplate],
            config: TimetableConfig,
            training_blocks,
            course_constraints=None,
            enable_week_scheduler: bool = True,
            teacher_task_df=None,
            class_info_df=None,
            semester_task_df=None,
            class_student_df=None,
            dormitory_distance_df=None,
            room_info_df=None,
            teacher_task_file=None
        ):

        self.templates = templates
        self.config = config
        self.training_blocks = training_blocks
        self.course_constraints = course_constraints
        # self.n_course = len(templates)
        self.enable_week_scheduler = enable_week_scheduler
        self.class_info_df = class_info_df
        self.semester_task_df = semester_task_df
        self.teacher_task_df = teacher_task_df
        self.class_student_df = class_student_df
        self.dormitory_distance_df = dormitory_distance_df
        self.room_info_df = room_info_df
        self.teacher_task_file = teacher_task_file

    def export_week_schedule(self, filepath="week_schedule.xlsx"):

        filepath = Path(filepath)

        if not filepath.is_absolute():
            filepath = Path(__file__).resolve().parent / filepath

        rows = []

        for tpl in self.templates:
            rows.append({

                "课程Session":
                    tpl.name,

                "课程":
                    tpl.course_group_id,

                "课程类型":
                    ",".join(tpl.course_types),

                "子序":
                    tpl.order,

                "开始周":
                    tpl.start_week,

                "结束周":
                    tpl.end_week,

                "BlockedWeeks":
                    ",".join(
                        str(w)
                        for w in sorted(tpl.blocked_weeks)
                    ),

                "每周次数":
                    tpl.sessions_per_week,

                "总课时":
                    tpl.total_hours,

                "教师":
                    ", ".join(tpl.teacher_names),

                "班级":
                    ", ".join(tpl.class_names),

                "Duration":
                    tpl.end_week - tpl.start_week + 1,

                "SessionLength":
                    tpl.session_length,
            })

        df = pd.DataFrame(rows)
        df.to_excel(filepath, index=False)

        print(f"Week schedule exported to {filepath}")
    
    def build_session_preference_masks(self):

        C = len(self.templates)
        D = self.config.days_per_week
        S = self.config.slots_per_day
        T = D * S

        pre_time = bm.zeros((C, T), dtype=bm.int32)
        forb_time = bm.zeros((C, T), dtype=bm.int32)

        for i, tpl in enumerate(self.templates):

            for d in tpl.forbidden_days:

                if d >= D:
                    raise ValueError(
                        f"Course '{tpl.name}': forbidden_day {d} out of range"
                    )
                
                for s in range(S):
                    forb_time[i, d * S + s] = 1

            for d in tpl.preferred_days:

                if d >= D:
                    raise ValueError(
                        f"Course '{tpl.name}': preferred_day {d} out of range"
                    )
                
                for s in range(S):
                    pre_time[i, d * S + s] = 1

            for s in tpl.forbidden_slots:

                if s >= S:
                    raise ValueError(
                        f"Course '{tpl.name}': forbidden_slot {s} out of range"
                    )
                
                for d in range(D):
                    forb_time[i, d * S + s] = 1

            for s in tpl.preferred_slots:

                if s >= S:
                    raise ValueError(
                        f"Course '{tpl.name}': preferred_slot {s} out of range"
                    )
                
                for d in range(D):
                    pre_time[i, d * S + s] = 1

            for (d, s) in tpl.forbidden_days_slots:

                if d >= D or s >= S:
                    raise ValueError(
                        f"Course '{tpl.name}': forbidden specific time "
                        f"({d},{s}) out of range"
                    )
                
                forb_time[i, d * S + s] = 1

            for (d, s) in tpl.preferred_days_slots:

                if d >= D or s >= S:
                    raise ValueError(
                        f"Course '{tpl.name}': preferred specific time "
                        f"({d},{s}) out of range"
                    )
                
                pre_time[i, d * S + s] = 1

            mask = forb_time[i] == 1
            pre_time[i, mask] = 0

        return dict(
            preferred_time=pre_time,
            forbidden_time=forb_time
        )

    def _validate_config(self):

        if self.config.weeks <= 0:
            raise ValueError("weeks must be positive")

        if self.config.days_per_week <= 0:
            raise ValueError("days_per_week must be positive")

        if self.config.slots_per_day <= 0:
            raise ValueError("slots_per_day must be positive")

    
    def _compute_num_rooms(self, session_data):

        analyzer = SessionRoomLowerBoundAnalyzer(
            session_start_week=session_data["session_start_week"] - 1,
            session_end_week=session_data["session_end_week"] - 1,

            session_duration=session_data["session_duration"],
            session_teacher=session_data["session_teacher"],
            session_class=session_data["session_class"],
            session_rooms=session_data["session_rooms"],
            weeks=self.config.weeks,
            days_per_week=self.config.days_per_week,
            slots_per_day=self.config.slots_per_day,

            global_forbidden_time=self.build_global_forbidden_time()
        )
        return analyzer.analyze()
         
    def build_global_forbidden_time(self):

        T = self.config.days_per_week * self.config.slots_per_day
        global_forbidden_time = bm.zeros(T)

        if self.config.global_forbidden is not None:
            for d, s in self.config.global_forbidden:
                t = d * self.config.slots_per_day + s
                global_forbidden_time[t] = 1

        return global_forbidden_time
    
    def build_week_scheduler(self):

        graph = CourseGraphBuilder(self.templates).build()
        
        scheduler = WeekScheduler(
            graph, 
            self.config.weeks, 
            self.course_constraints, 
            self.training_blocks
        )
        start, end = scheduler.run()

        start, end, blocked_weeks = \
            scheduler.apply_training_blocks(
                start,
                end
            )

        for i, tpl in enumerate(self.templates):

            tpl.start_week = int(start[i])
            tpl.end_week = int(end[i])

            tpl.blocked_weeks = blocked_weeks.get(i, set())

    def _validate_problem(self, problem):

        # ---------- Block-level ----------
        assert (problem.unit_start_week <= problem.unit_end_week).all()
        assert (problem.unit_class.sum(axis=1) > 0).all()
        assert (problem.unit_teacher.sum(axis=1) > 0).all()
        assert (problem.unit_sessions_per_week >= 1).all()
        assert (problem.unit_room >= 0).all()

        # ---------- Session-level ----------
        n_session = problem.session_of_block.shape[0]

        # mapping
        assert (problem.session_of_block >= 0).all()
        assert (problem.session_of_block < problem.n_course).all()

        # teacher / class
        assert (problem.session_teacher.shape[0] == n_session)
        assert (problem.session_class.shape[0] == n_session)
        assert (problem.session_teacher.sum(axis=1) > 0).all()
        assert (problem.session_class.sum(axis=1) > 0).all()

        # room
        for i, rooms in enumerate(problem.session_rooms):

            assert len(rooms) > 0, (
                f"session {i} has empty room requirement"
            )

            assert all(
                room >= 0
                for room in rooms
            ), (
                f"session {i} has invalid room type: {rooms}"
            )

        # week
        assert (problem.session_start_week <= problem.session_end_week).all()

        # duration
        assert (problem.session_duration > 0).all()

        # type
        for i, types in enumerate(problem.session_types):

            assert len(types) > 0, (
                f"session {i} has empty course types"
            )

            assert all(
                t >= 0
                for t in types
            ), (
                f"session {i} has invalid course types: {types}"
            )
    
    def _build_room_metadata(self, session_data):

        def normalize_class_group(x):
            text = str(x).replace("级", "").replace("；", ";")
            return tuple(sorted(name.strip() for name in text.split(";") if name.strip()))

        session_of_block = session_data["session_of_block"]

        task_rows = self.teacher_task_df
        if task_rows is None:
            task_rows = self.semester_task_df
        class_codes_by_course = defaultdict(list)
        main_class_by_code = {}
        college_by_code = {}
        if task_rows is not None:
            for _, row in task_rows.iterrows():
                if pd.isna(row["教学班"]):
                    continue

                teaching_class = str(row["教学班"]).strip()
                course_name = str(row["课程名称"]).strip()
                class_group = normalize_class_group(row["教学班组成"])
                class_codes_by_course[course_name, class_group].append(teaching_class)

                main_class = row.get("主教学班")
                if pd.notna(main_class) and str(main_class).strip():
                    main_class_by_code[teaching_class] = str(main_class).strip()

                college = row.get("开课学院")
                if pd.notna(college):
                    college_by_code[teaching_class] = str(college).strip()

        student_lookup = {}

        # 学生构成表可能重复导出同一教学班的相同统计记录。
        student_rows = self.class_student_df.assign(
            教学班=self.class_student_df["教学班"].astype("string").str.strip()
        ).drop_duplicates()
        for teaching_class, group in student_rows.groupby("教学班"):

            group = group.copy()

            male_count = group["男生数"].fillna(0).sum()

            female_count = group["女生数"].fillna(0).sum()

            group["total_students"] = group["男生数"].fillna(0) + group["女生数"].fillna(0)

            dominant_row = group.loc[group["total_students"].idxmax()]

            student_lookup[
                str(teaching_class).strip()
            ] = {

                "male_count": int(male_count),

                "female_count": int(female_count),

                "male_dorm":
                    dominant_row["男生人数最多的楼栋名称"],

                "female_dorm":
                    dominant_row["女生人数最多的楼栋名称"],
            }
        
        block_ids = bm.unique(session_of_block)

        course_profiles = {}

        missing_teaching_classes = []

        for block_id in block_ids:

            session_idx_list = bm.where(session_of_block == block_id)[0]
            course_templates = [self.templates[idx] for idx in session_idx_list]

            room_requirements = {}

            for tpl in course_templates:

                for ctype, room in zip(
                    tpl.course_types,
                    tpl.course_rooms
                ):

                    room_requirements[ctype] = int(room)

            tpl0 = course_templates[0]
            course_name = tpl0.name.split("#")[0].strip()
            class_group = ";".join(tpl0.class_names).strip()

            teaching_classes = [
                tpl.teaching_class for tpl in course_templates if tpl.teaching_class
            ]
            if not teaching_classes:
                teaching_classes = class_codes_by_course.get(
                    (course_name, normalize_class_group(class_group)), []
                )
            main_classes = [
                tpl.main_teaching_class for tpl in course_templates if tpl.main_teaching_class
            ]
            main_classes.extend(
                main_class_by_code[code] for code in teaching_classes if code in main_class_by_code
            )
            main_classes_in_unit = [code for code in teaching_classes if code in main_classes]
            candidates = list(dict.fromkeys(main_classes_in_unit + teaching_classes + main_classes))
            teaching_class = next(
                (code for code in candidates if code in student_lookup),
                candidates[0] if candidates else None,
            )
            profile = student_lookup.get(teaching_class)

            if profile is None:

                missing_teaching_classes.append({
                    "course_name": course_name,
                    "class_group": class_group,
                    "teaching_class": teaching_class,
                })

                continue

            # 外语专属课程
            # 找班级所属学院
            class_names = tpl0.class_names
            class_colleges = set(
                self.class_info_df.loc[
                    self.class_info_df["班级"].isin(class_names), "学院"
                ].astype(str).str.strip().tolist()
            )

            # 判断课程开课学院
            course_college = next(
                (college_by_code[code] for code in [teaching_class, *candidates] if code in college_by_code),
                "",
            )

            # 判断是否外院保留课程
            is_foreign_reserved = (
                course_college == "外国语学院" and class_colleges == {"外国语学院"}
            )

            traffic_weight = profile["male_count"] + profile["female_count"]

            gender_weight = profile["male_count"] + 1.5 * profile["female_count"]
            
            course_profiles[int(block_id)] = {

                "course_name": course_name,
                "class_group": class_group,
                "teaching_class": teaching_class,

                "room_requirements": room_requirements,

                "male_count": profile["male_count"],
                "female_count": profile["female_count"],

                "male_dorm": profile["male_dorm"],
                "female_dorm": profile["female_dorm"],

                "student_count": traffic_weight,
                "weighted_students": gender_weight,

                "traffic_weight": traffic_weight,
                "gender_weight": gender_weight,

                "is_foreign_reserved": is_foreign_reserved,

                "preferred_buildings":
                    ["外语楼"] if is_foreign_reserved else [],

                "priority_key": (
                    not is_foreign_reserved,
                    -traffic_weight,
                    -gender_weight,
                ),
            }

        print("\n===== MISSING TEACHING CLASSES =====")

        for row in missing_teaching_classes:
            print(row)

        print(f"缺失教学班数量: {len(missing_teaching_classes)}")
        
        # ==================================================
        # Distance Matrix
        # ==================================================

        distance_df = self.dormitory_distance_df

        # 所有教学楼名称
        building_names = [
            c
            for c in distance_df.columns
            if c not in ["序号", "宿舍区"]
        ]

        # 教学楼 -> 下标
        building_index = {
            b: i
            for i, b in enumerate(building_names)
        }

        # 所有宿舍区名称
        dorm_names = (
            distance_df["宿舍区"]
            .astype(str)
            .str.strip()
            .tolist()
        )

        # 宿舍区 -> 下标
        dorm_index = {
            d: i
            for i, d in enumerate(dorm_names)
        }

        # 距离矩阵
        distance_matrix = (
            distance_df[building_names]
            .to_numpy(dtype=float)
        )

        room_type_map = {
            "不需要": 0,
            "多媒体教室": 1,
            "语音教室": 2,
            "计算中心": 3,
        }

        rooms = {}

        buildings = {}

        rooms_by_type = {
            1: [],
            2: [],
            3: [],
        }

        for room_id, row in self.room_info_df.iterrows():

            building = str(row["教学区"]).strip()

            room_name = str(row["教室名称"]).strip()

            capacity = int(row["教室容量"])

            room_type = room_type_map[str(row["属性"]).strip()]

            rooms[room_id] = {

                "name": room_name,

                "building": building,

                "capacity": capacity,

                "room_type": room_type,
            }

            if building not in buildings:

                buildings[building] = []

            buildings[building].append(room_id)

            if room_type > 0:

                rooms_by_type[room_type].append(room_id)
        
        return {
            "distance_matrix": distance_matrix,
            "dorm_index": dorm_index,
            "building_index": building_index,
            "rooms": rooms,
            "buildings": buildings,
            "rooms_by_type": rooms_by_type,
            "course_profiles": course_profiles,
        }
    
    def build(self):

        # ---------- Stage 0: week scheduling ----------
        if self.enable_week_scheduler:
            self.build_week_scheduler()
            # self.export_week_schedule()

        # ---------- Stage 1: unit construction ----------
        units = CourseUnitBuilder(self.templates).build()
        num_units = len(units)

        # ---------- Stage 2: tensor encoding ----------
        unit_data = UnitTensorBuilder(units, self.templates).build()

        class_ids = unit_data["class_ids"]
        teacher_ids = unit_data["teacher_ids"]

        unit_class = unit_data["unit_class"]
        unit_teacher = unit_data["unit_teacher"]
        unit_room = unit_data["unit_room"]

        vectors = dict(
            unit_start_week=unit_data["start_week"],
            unit_end_week=unit_data["end_week"],
            unit_sessions_per_week=unit_data["unit_sessions_per_week"],
            unit_session_durations=unit_data["unit_session_durations"],
            course_student_count=bm.zeros(num_units, dtype=bm.int32)
        )
        
        self.n_course = unit_class.shape[0]

        # ---------- Stage 3: session construction ----------
        session_data = SessionTensorBuilder(
            templates=self.templates,
            units=units,
            teacher_ids=teacher_ids,
            class_ids=class_ids,
            weeks=self.config.weeks   
        ).build()

        room_metadata = self._build_room_metadata(session_data)

        # ---------- Stage 4: preference masks ----------
        preference_masks = self.build_session_preference_masks()
        global_forbidden_time = self.build_global_forbidden_time()

        # ---------- Stage 5: resource estimation ----------
        self._validate_config()

        # num_rooms = self._compute_num_rooms(
        #     session_data
        # )
        num_rooms = bm.array([999, 277, 15, 22])
        
        # ---------- Stage 6: assemble ----------
        problem = TimetableProblem(
            n_course=self.n_course,
            n_class=len(class_ids),
            n_teacher=len(teacher_ids),
            weeks=self.config.weeks,
            days_per_week=self.config.days_per_week,
            slots_per_day=self.config.slots_per_day,
            class_ids=class_ids,
            teacher_ids=teacher_ids,
            unit_class=unit_class,
            unit_teacher=unit_teacher,
            unit_room=unit_room,
            num_rooms=num_rooms,
            room_metadata=room_metadata,
            preferred_time=preference_masks["preferred_time"],
            forbidden_time=preference_masks["forbidden_time"],
            global_forbidden_time=global_forbidden_time,
            **vectors,
            session_of_block=session_data["session_of_block"],
            session_teacher=session_data["session_teacher"],
            session_class=session_data["session_class"],
            session_rooms=session_data["session_rooms"],
            session_start_week=session_data["session_start_week"],
            session_end_week=session_data["session_end_week"],
            session_duration=session_data["session_duration"],
            session_spw=session_data["session_spw"],
            session_order=session_data["session_order"],
            session_has_order=session_data["session_has_order"],
            session_types=session_data["session_types"],
            session_repeat_group=session_data["session_repeat_group"],
            session_repeat_index=session_data["session_repeat_index"],
            session_repeat_count=session_data["session_repeat_count"],
            session_student_count=session_data["session_student_count"],
            session_blocked_week_mask=session_data["session_blocked_week_mask"],
            teacher_task_template_df=(
                self.teacher_task_df.copy(deep=True)
                if self.teacher_task_df is not None
                else None
            ),
            teacher_task_template_file=self.teacher_task_file
        )

        self._validate_problem(problem)

        return problem
