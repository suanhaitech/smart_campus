import os
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent

def export_courses_canonical_debug(
    self,
    ordered_units,
    output_path=None
):

    if output_path is None:
        output_path = (
            Path(__file__).resolve().parent /
            "courses_canonical_debug-1.xlsx"
        )

class SchoolCourseLoader:
 
    ROOM_TYPE_ENCODING = {

        "不需要": 0,

        "多媒体教室": 1,

        "语音教室": 2,

        "计算中心": 3
    }

    DEFAULT_ROOM_MAPPING = {

        "理论": 1,

        "听力": 2,

        "上机": 3,

        "实践": 0,

        "实验": 0,

        "线上": 0,

        "调查": 0,

        "讲座": 0
    }

    TYPE_ORDER_PATTERN = [
        "理论",
        "实践",
        "实验",
        "上机",
        "听力",
        "线上",
        "调查",
        "讲座"
    ]

    TYPE_MAPPING = {
        "理论学时": "理论",
        "实践学时": "实践",
        "实验学时": "实验",
        "上机学时": "上机",
        "听力学时": "听力",
        "线上学时": "线上",
        "调查学时": "调查",
        "讲座学时": "讲座"
    }

    def __init__(
        self,
        teacher_task_path,
        semester_task_path,
        class_student_map_path,
        priority_courses_path,
        dormitory_distance_path,
        room_info_path,
        class_info_path,
        calendar_data
    ):

        # ---------------------------------
        # file paths
        # ---------------------------------
        self.teacher_task_path = teacher_task_path

        self.semester_task_path = semester_task_path

        self.class_student_map_path = (
            class_student_map_path
        )

        self.priority_courses_path = (
            priority_courses_path
        )

        self.dormitory_distance_path = (
            dormitory_distance_path
        )

        self.room_info_path = room_info_path

        self.class_info_path = class_info_path

        # ---------------------------------
        # calendar option
        # ---------------------------------
        self.calendar_data = calendar_data

        # ---------------------------------
        # raw dataframe containers
        # ---------------------------------
        self.teacher_task_df = None

        self.semester_task_df = None

        self.class_student_df = None

        self.priority_courses_df = None

        self.distance_df = None

        self.room_info_df = None

        self.class_info_df = None

    def _read_table(self, filepath):

        # ---------------------------------
        # file existence check
        # ---------------------------------
        if not os.path.exists(filepath):

            raise FileNotFoundError(
                f"File not found: {filepath}"
            )

        ext = os.path.splitext(filepath)[1].lower()

        # ---------------------------------
        # Excel
        # ---------------------------------
        if ext in [".xlsx", ".xls"]:

            return pd.read_excel(filepath)

        # ---------------------------------
        # CSV
        # ---------------------------------
        elif ext == ".csv":

            try:

                return pd.read_csv(
                    filepath,
                    encoding="utf-8"
                )

            except UnicodeDecodeError:

                try:

                    return pd.read_csv(
                        filepath,
                        encoding="utf-8-sig"
                    )

                except UnicodeDecodeError:

                    return pd.read_csv(
                        filepath,
                        encoding="gbk"
                    )

        # ---------------------------------
        # unsupported
        # ---------------------------------
        else:

            raise ValueError(
                f"Unsupported file format: {ext}"
            )

    def load(self):

        # ---------------------------------
        # load tables
        # ---------------------------------
        self.teacher_task_df = self._read_table(
            self.teacher_task_path
        )

        self.semester_task_df = self._read_table(
            self.semester_task_path
        )

        self.class_student_df = self._read_table(
            self.class_student_map_path
        )

        self.priority_courses_df = self._read_table(
            self.priority_courses_path
        )

        self.distance_df = self._read_table(
            self.dormitory_distance_path
        )

        self.room_info_df = self._read_table(
            self.room_info_path
        )

        self.class_info_df = self._read_table(
            self.class_info_path
        )

        # ---------------------------------
        # debug output
        # ---------------------------------
        print(
            "教师任务落实:",
            self.teacher_task_df.shape
        )

        print(
            "学期任务落实:",
            self.semester_task_df.shape
        )

        print(
            "教学班学生构成情况中间表:",
            self.class_student_df.shape
        )

        print(
            "先行排课课程:",
            self.priority_courses_df.shape
        )

        print(
            "宿舍区到教学区距离表:",
            self.distance_df.shape
        )

        print(
            "教室信息表:",
            self.room_info_df.shape
        )

        print(
            "班级信息表:",
            self.class_info_df.shape
        )

        print(
            "Calendar Loaded:",
            self.calendar_data is not None
        )

        return self
    
    def parse_course_groups(self):

        course_groups = {}

        for _, row in self.teacher_task_df.iterrows():

            # ---------------------------------
            # group key
            # ---------------------------------
            course_name = str(
                row["课程名称"]
            ).strip()

            class_composition = str(
                row["教学班组成"]
            ).strip()

            group_key = (
                course_name,
                class_composition
            )

            # ---------------------------------
            # create group
            # ---------------------------------
            if group_key not in course_groups:

                course_groups[group_key] = []

            # ---------------------------------
            # append row
            # ---------------------------------
            course_groups[group_key].append(row)

        return course_groups
    
    def parse_course_components(self, course_groups):

        parsed_groups = []

        for group_key, rows in course_groups.items():

            # ---------------------------------
            # basic info
            # ---------------------------------
            course_name, class_composition = group_key

            first_row = rows[0]

            student_count = int(
                first_row["选课人数"]
            )

            parsed_group = {
                "course_name": course_name,

                "class_composition": (
                    class_composition
                ),

                "student_count": student_count,

                "components": []
            }

            # ---------------------------------
            # parse components
            # ---------------------------------
            for row in rows:

                raw_type = str(
                    row["学时类型"]
                ).strip()

                course_type = self.TYPE_MAPPING.get(
                    raw_type,
                    raw_type
                )

                teacher_id = str(
                    row["教工号"]
                ).strip()

                teacher_name = str(
                    row["教师名称"]
                ).strip()

                teacher_key = (
                    teacher_id + teacher_name
                )

                # ---------------------------------
                # forbidden start periods
                # ---------------------------------
                remark = row["备注"]

                forbidden_start_periods = []

                if remark in [1, "1", 1.0]:

                    forbidden_start_periods = [1]

                component = {

                    "course_type": course_type,

                    "raw_hour_type": str(
                        row["学时类型"]
                    ).strip(),

                    "course_week_hours": str(
                        row["课程周学时"]
                    ).strip(),

                    "note": row["选课备注"],

                    "hours": int(
                        row["任务学时"]
                    ),

                    "teaching_class": str(
                        row["教学班"]
                    ).strip(),

                    "main_teaching_class": (
                        None
                        if pd.isna(
                            row["主教学班"]
                        )
                        else str(
                            row["主教学班"]
                        ).strip()
                    ),

                    "teacher_id": teacher_id,

                    "teacher_name": teacher_name,

                    "teacher_key": teacher_key,

                    "teaching_location": row["教学地点"],

                    "forbidden_start_periods":
                        forbidden_start_periods,

                    "required_week_range":
                        None
                        if pd.isna(
                            row["要求起始结束周"]
                        )
                        else str(
                            row["要求起始结束周"]
                        ).strip(),

                    "required_start_week": (
                        None
                        if pd.isna(
                            row["要求起始周"]
                        )
                        else int(float(
                            row["要求起始周"]
                        ))
                    ),

                    "required_end_week": (
                        None
                        if pd.isna(
                            row["要求结束周"]
                        )
                        else int(float(
                            row["要求结束周"]
                        ))
                    )
                }

                parsed_group["components"].append(
                    component
                )

            parsed_groups.append(parsed_group)

        return parsed_groups
    
    def parse_type_sequence(
        self,
        course_week_hours,
        note
    ):

        # ---------------------------------
        # normalize
        # ---------------------------------
        course_week_hours = str(
            course_week_hours
        )

        # ---------------------------------
        # split by "-"
        # ---------------------------------
        parts = course_week_hours.split("-")

        type_sequence = []

        # ---------------------------------
        # recover sequence in real order
        # ---------------------------------
        for part in parts:

            part = part.strip()

            for t in self.TYPE_ORDER_PATTERN:

                keyword = f"{t}学时"

                if keyword in part:

                    type_sequence.append(t)

                    break

        # ---------------------------------
        # note override
        # ---------------------------------

        if "理论" in type_sequence:

            non_theory = [

                t

                for t in type_sequence

                if t != "理论"
            ]

            # 理论在前
            if note in [1, "1", 1.0]:

                type_sequence = (
                    ["理论"]
                    +
                    non_theory
                )

            # 理论在后
            elif note in [3, "3", 3.0]:

                type_sequence = (
                    non_theory
                    +
                    ["理论"]
                )

        return type_sequence
    
    def parse_teacher_sequence(
        self,
        teaching_class
    ):

        matched = self.semester_task_df[

            self.semester_task_df["教学班"]
            == teaching_class
        ]

        if len(matched) == 0:

            return []

        row = matched.iloc[0]

        teacher_ids = str(
            row["教工号"]
        ).split(",")

        teacher_names = str(
            row["教师名称"]
        ).split(",")

        teacher_sequence = []

        for tid, tname in zip(
            teacher_ids,
            teacher_names
        ):

            tid = tid.strip()

            tname = tname.strip()

            teacher_key = tid + tname

            teacher_sequence.append(
                teacher_key
            )

        return teacher_sequence
    
    def build_teacher_stage_units(
        self,
        comps,
        weekly_frequency,
        single_hours=2
    ):

        # ---------------------------------
        # expand to hour sequence
        # ---------------------------------

        hour_teachers = []

        for comp in comps:

            teacher_key = comp["teacher_key"]

            hour_teachers.extend(

                [teacher_key]

                * int(comp["hours"])
            )

        # ---------------------------------
        # convert hours -> lessons
        # ---------------------------------

        lesson_teachers = []

        idx = 0

        while idx < len(hour_teachers):

            lesson_hours = hour_teachers[
                idx:
                idx + single_hours
            ]

            teacher_pattern = ";".join(
                sorted(
                    set(lesson_hours)
                )
            )

            lesson_teachers.append(
                teacher_pattern
            )

            idx += single_hours

        # ---------------------------------
        # pack lessons into weeks
        # ---------------------------------
        stage_units = []

        idx = 0

        while idx < len(lesson_teachers):

            week_lessons = lesson_teachers[
                idx:
                idx + weekly_frequency
            ]

            teacher_pattern = ";".join(
                week_lessons
            )

            if len(set(week_lessons)) == 1:

                teacher_pattern = week_lessons[0]

            else:

                teacher_pattern = ";".join(
                    week_lessons
                )

            stage_units.append({

                "teacher_key":
                    teacher_pattern,

                "lesson_count":
                    len(week_lessons)
            })

            idx += weekly_frequency

        # ---------------------------------
        # merge consecutive patterns
        # ---------------------------------
        merged_units = []

        for stage in stage_units:

            stage_hours = (
                stage["lesson_count"]
                *
                single_hours
            )

            if (
                len(merged_units) > 0
                and
                merged_units[-1]["teacher_key"]
                == stage["teacher_key"]
            ):

                merged_units[-1]["hours"] += (
                    stage_hours
                )

            else:

                merged_units.append({

                    "teacher_key":
                        stage["teacher_key"],

                    "teacher_keys":
                        stage["teacher_key"].split(";"),
                    
                    "hours":
                        stage_hours
                })

        return merged_units

    
    def build_ordered_course_units(
        self,
        parsed_groups
    ):

        ordered_units = []

        # ---------------------------------
        # parse every course group
        # ---------------------------------
        for group in parsed_groups:

            components = group["components"]

            course_total_hours = sum(
                comp["hours"]
                for comp in components
            )

            weekly_frequency = (
                3
                if course_total_hours > 64
                else 2
            )

            lesson_sequence = (
                self.build_lesson_sequence(
                    group,
                    weekly_frequency
                )
            )

            week_patterns = (
                self.build_week_patterns(
                    lesson_sequence,
                    weekly_frequency
                )
            )

            group_units = (
                self.merge_week_patterns(
                    week_patterns,
                    group,
                    weekly_frequency
                )
            )
            
            ordered_units.extend(group_units)

        return ordered_units
    
    def infer_group_room_types(
        self,
        group_units
    ):

        # ---------------------------------
        # step1:
        # default room assignment
        # ---------------------------------
        for unit in group_units:

            course_type = unit["course_type"]

            unit["room_type"] = (
                self.DEFAULT_ROOM_MAPPING.get(
                    course_type,
                    0
                )
            )

        # ---------------------------------
        # step2:
        # group-level override
        # location == 1
        # ---------------------------------
        has_location_1 = False

        for unit in group_units:

            location = unit.get(
                "teaching_location",
                None
            )

            if pd.isna(location):

                continue

            location = str(location).strip()

            if location == "1":

                has_location_1 = True

                break

        # whole group -> multimedia
        if has_location_1:

            for unit in group_units:

                unit["room_type"] = 1

            return group_units

        # ---------------------------------
        # step3:
        # component-level rules
        # ---------------------------------
        for unit in group_units:

            location = unit.get(
                "teaching_location",
                None
            )

            if pd.isna(location):

                continue

            location = str(location).strip()

            # ---------------------------------
            # rule 0
            # current component only
            # ---------------------------------
            if location == "0":

                unit["room_type"] = 0

            # ---------------------------------
            # specified location
            # current component only
            # ---------------------------------
            elif location not in [
                "0",
                "1",
                "2"
            ]:

                unit["room_type"] = 0

        # ---------------------------------
        # step4:
        # cross-component rule
        # location == 2
        # ---------------------------------
        for unit in group_units:

            location = unit.get(
                "teaching_location",
                None
            )

            if pd.isna(location):

                continue

            location = str(location).strip()

            if location != "2":

                continue

            current_type = unit[
                "course_type"
            ]

            main_teaching_class = unit[
                "main_teaching_class"
            ]

            # locate main theory unit
            for target in group_units:

                if (

                    target["teaching_class"]
                    ==
                    main_teaching_class

                    and

                    target["course_type"]
                    == "理论"
                ):

                    # 上机
                    if current_type == "上机":

                        target["room_type"] = 3

                    # 听力
                    elif current_type == "听力":

                        target["room_type"] = 2

                    # 实践 / 实验 / 线上
                    else:

                        target["room_type"] = 0

        return group_units
    
    def export_courses_canonical_debug(
        self,
        ordered_units,
        output_path="courses_canonical_debug-1.xlsx"
    ):
        output_path = Path(output_path)

        if not output_path.is_absolute():
            output_path = BASE_DIR / output_path

        export_rows = []

        for unit in ordered_units:

            row = {

                # ---------------------------------
                # canonical fields
                # ---------------------------------
                "课程":
                    unit.get("course_name", ""),

                "课程类型":
                    unit.get("course_type", ""),

                "子序":
                    unit.get("order", ""),

                "前提课程": "",

                "总课时数":
                    unit.get("hours", ""),

                "单次课时":
                    unit.get("single_hours", ""),

                "每周次数":
                    unit.get("weekly_frequency", ""),

                "班级":
                    unit.get("class_composition", ""),

                "人数":
                    unit.get("student_count", ""),

                "教师":
                    unit.get("teacher_key", ""),

                "教室类型":
                    unit.get("room_type", ""),

                "偏好日期": "",

                "禁止日期": "",

                "偏好起始节次": "",

                "禁止起始节次":
                    ",".join(
                        map(
                            str,
                            unit.get(
                                "forbidden_start_periods",
                                []
                            )
                        )
                    ),

                "偏好具体时间": "",

                "禁止具体时间": "",

                # ---------------------------------
                # week requirements
                # ---------------------------------
                "要求起始结束周":
                    unit.get(
                        "required_week_range",
                        ""
                    ),

                "要求起始周":
                    unit.get(
                        "required_start_week",
                        ""
                    ),

                "要求结束周":
                    unit.get(
                        "required_end_week",
                        ""
                    ),

                # ---------------------------------
                # debug fields
                # ---------------------------------
                "课程周学时":
                    unit.get(
                        "course_week_hours",
                        ""
                    ),

                "选课备注":
                    unit.get(
                        "note",
                        ""
                    ),

                "教学地点":
                    unit.get(
                        "teaching_location",
                        ""
                    ),

                "教学班":
                    unit.get(
                        "teaching_class",
                        ""
                    ),

                "主教学班":
                    unit.get(
                        "main_teaching_class",
                        ""
                    )
            }
            
            export_rows.append(row)

        export_df = pd.DataFrame(
            export_rows
        )

        export_df.to_excel(output_path, index=False)

        print(
            f"导出完成: {output_path}"
        )
        print(
            f"shape: {export_df.shape}"
        )

    def build_lesson_sequence(self, group, weekly_frequency):

        components = group["components"]

        course_week_hours = components[0][
            "course_week_hours"
        ]

        note = None

        for comp in components:

            if not pd.isna(comp["note"]):

                note = comp["note"]

                break

        type_sequence = self.parse_type_sequence(
            course_week_hours,
            note
        )

        type_bucket = {}

        for comp in components:

            ctype = comp["course_type"]

            if ctype not in type_bucket:

                type_bucket[ctype] = []

            type_bucket[ctype].append(comp)

        lessons = []

        for ctype in type_sequence:

            if ctype not in type_bucket:

                continue

            comps = type_bucket[ctype]
        
            teaching_class = comps[0][
                "teaching_class"
            ]

            teacher_sequence = (
                self.parse_teacher_sequence(
                    teaching_class
                )
            )

            comps.sort(
                key=lambda x:

                teacher_sequence.index(
                    x["teacher_key"]
                )

                if x["teacher_key"]
                in teacher_sequence

                else 999
            )

            for comp in comps:

                lesson_count = comp["hours"] // 2
        
                for _ in range(lesson_count):

                    lessons.append({

                        "course_type":
                            comp["course_type"],

                        "teacher_key":
                            comp["teacher_key"],

                        "room_type":
                            self.resolve_lesson_room_type(
                                comp,
                                group
                            ),

                        "component":
                            comp
                    })

        return lessons

    def resolve_lesson_room_type(self, comp, group):

        ctype = comp["course_type"]

        # -------------------------
        # 默认教室类型
        # -------------------------
        default_room_type = (
            self.DEFAULT_ROOM_MAPPING.get(
                ctype,
                0
            )
        )

        # -------------------------
        # 当前component教学地点
        # -------------------------
        location = comp["teaching_location"]

        if pd.isna(location):

            location = ""

        location = str(location).strip()

        # -------------------------
        # 课时级规则
        # 优先级最高
        # -------------------------

        # 已指定教室
        if (
            location
            and
            location not in ["0", "1", "2"]
        ):

            return 0

        # 不需要教室
        if location == "0":

            return 0

        # -------------------------
        # 课程级规则扫描
        # -------------------------
        has_location_1 = False
        has_location_2 = False

        for comp2 in group["components"]:

            loc = comp2["teaching_location"]

            if pd.isna(loc):

                continue

            loc = str(loc).strip()

            if loc == "1":

                has_location_1 = True

            elif loc == "2":

                has_location_2 = True

        # -------------------------
        # 教学地点=1
        # 整个课程统一多媒体
        # -------------------------
        if has_location_1:

            return 1

        # -------------------------
        # 教学地点=2
        # 理论课跟随非理论课
        # -------------------------
        if has_location_2:

            if ctype == "理论":

                for comp2 in group["components"]:

                    other_type = (
                        comp2["course_type"]
                    )

                    if other_type != "理论":

                        return (
                            self.DEFAULT_ROOM_MAPPING.get(
                                other_type,
                                0
                            )
                        )

        # -------------------------
        # 默认规则
        # -------------------------
        return default_room_type

    def build_week_patterns(self, lesson_sequence, weekly_frequency):
        
        week_patterns = []

        idx = 0

        while idx < len(lesson_sequence):

            week_lessons = lesson_sequence[
                idx:
                idx + weekly_frequency
            ]

            week_patterns.append({

                "lessons": week_lessons,

                "lesson_count": len(week_lessons)
            })

            idx += weekly_frequency

        return week_patterns

    def merge_week_patterns(self, week_patterns, group, weekly_frequency):
        
        merged = []

        week_hours = (
            weekly_frequency * 2
        )

        for week in week_patterns:

            course_types = [
                lesson["course_type"]
                for lesson in week["lessons"]
            ]

            teacher_keys = [
                lesson["teacher_key"]
                for lesson in week["lessons"]
            ]

            room_types = [
                str(lesson["room_type"])
                for lesson in week["lessons"]
            ]

            if (
                len(set(course_types)) == 1 
                and 
                len(set(teacher_keys)) == 1
                and
                len(set(room_types)) == 1
                ):

                course_pattern = course_types[0]
                teacher_pattern = teacher_keys[0]
                room_pattern = room_types[0]

            else:

                course_pattern = ",".join(course_types)
                teacher_pattern = ";".join(teacher_keys)
                room_pattern = ",".join(room_types)
            
            pattern_key = (
                course_pattern,
                teacher_pattern,
                room_pattern
            )

            if (
                len(merged) > 0
                and
                merged[-1]["pattern_key"]
                == pattern_key
            ):

                merged[-1]["hours"] += week_hours

                merged[-1]["lessons"].extend(
                    week["lessons"]
                )

            else:

                merged.append({

                    "pattern_key": pattern_key,

                    "course_type": course_pattern,

                    "teacher_key": teacher_pattern,

                    "room_type": room_pattern,

                    "hours": week_hours,

                    "lessons": week["lessons"]
                })

        seen_constraints = set()
        
        final_units = []
        
        order = 1

        for unit in merged:

            required_week_range = None
            required_start_week = None
            required_end_week = None

            constraint_comps = []

            for lesson in unit["lessons"]:

                comp = lesson["component"]

                key = (
                    comp["teacher_key"],
                    comp["course_type"]
                )

                if (
                    key not in seen_constraints 
                    and 
                    comp["required_start_week"] is not None
                ):
                    
                    required_start_week = comp["required_start_week"]

                    required_end_week = comp["required_end_week"]

                    constraint_comps.append(comp)

                    seen_constraints.add(key)

            if len(constraint_comps) == 1:

                comp = constraint_comps[0]

                required_week_range = (
                    comp["required_week_range"]
                )

                required_start_week = (
                    comp["required_start_week"]
                )

                required_end_week = (
                    comp["required_end_week"]
                )

            elif len(constraint_comps) > 1:

                print(
                    "[WARN] Multiple week constraints:",
                    group["course_name"],
                    "stage",
                    order
                )

            first_comp = (
                unit["lessons"][0]["component"]
            )

            course_forbidden_start_periods = set()

            for comp in group["components"]:

                course_forbidden_start_periods.update(
                    comp["forbidden_start_periods"]
                )

            course_forbidden_start_periods = sorted(
                course_forbidden_start_periods
            )

            final_units.append({

                "course_name": group["course_name"],

                "course_type": unit["course_type"],

                "teacher_key": unit["teacher_key"],

                "room_type": unit["room_type"],

                "order": order,

                "hours": unit["hours"],

                "class_composition": group["class_composition"],

                "student_count": group["student_count"],

                "single_hours": 2,

                "weekly_frequency": weekly_frequency,

                "raw_hour_type": first_comp["raw_hour_type"],

                "course_week_hours": first_comp["course_week_hours"],

                "note": first_comp["note"],

                "main_teaching_class": first_comp["main_teaching_class"],

                "teaching_class": first_comp["teaching_class"],

                "lessons": unit["lessons"],

                "forbidden_start_periods": course_forbidden_start_periods,

                "required_week_range": required_week_range,

                "required_start_week": required_start_week,

                "required_end_week": required_end_week,
            })

            order += 1

        return final_units