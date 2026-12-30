import os
import pandas as pd
from typing import List
from src.course_scheduling.course_template import CourseTemplate

def parse_int_sequence(cell):

    if pd.isna(cell):
        return []

    text = str(cell).strip()

    normalized = (
        text
        .replace("；", ",")
        .replace(";", ",")
        .replace("，", ",")
        .replace("、", ",")
    )

    values = []

    for token in normalized.split(","):

        token = token.strip()

        if not token:
            continue

        values.append(parse_int(token))

    return values

def parse_int(cell):

    if pd.isna(cell):
        raise TypeError("Missing integer value")

    if isinstance(cell, int):
        return cell

    if isinstance(cell, float):
        if cell.is_integer():
            return int(cell)

    if isinstance(cell, str):

        value = cell.strip()

        try:
            f = float(value)

            if f.is_integer():
                return int(f)

        except Exception:
            pass

    raise TypeError(f"Invalid integer: {cell}")


def parse_optional_int(cell):
    """
    Parse optional integer.
    """

    if pd.isna(cell):
        return None

    return parse_int(cell)


def parse_day_slot_pairs(cell, zero_based: bool = True):

    if pd.isna(cell):
        return []

    if not isinstance(cell, str):
        raise TypeError(
            f"Invalid day-slot list: {cell}"
        )

    normalized = (
        cell
        .replace("；", ",")
        .replace(";", ",")
        .replace("，", ",")
        .replace("、", ",")
    )

    items = [x.strip() for x in normalized.split(",") if x.strip()]

    pairs = []

    for item in items:

        if "-" not in item:
            raise TypeError(
                f"Invalid day-slot format: {item}"
            )

        d_str, s_str = item.split("-", 1)

        d = parse_int(d_str)
        s = parse_int(s_str)

        if zero_based:
            d -= 1
            s -= 1

        pairs.append((d, s))

    return pairs


def parse_int_list(cell, zero_based: bool = True):

    if pd.isna(cell):
        return None

    if isinstance(cell, (int, float)):
        values = [parse_int(cell)]

    elif isinstance(cell, str):

        normalized = (
            cell
            .replace("；", ",")
            .replace(";", ",")
            .replace("，", ",")
            .replace("、", ",")
        )

        items = [x.strip() for x in normalized.split(",") if x.strip()]

        values = [parse_int(x) for x in items]

    else:
        raise TypeError(
            f"Cannot parse integer list from cell: {cell}"
        )

    if zero_based:
        values = [v - 1 for v in values]

    return values


def parse_list(cell) -> List[str]:

    if pd.isna(cell):
        return []

    if isinstance(cell, str):

        normalized = (
            cell
            .replace("；", ",")
            .replace(";", ",")
            .replace("，", ",")
            .replace("、", ",")
        )

        return [x.strip() for x in normalized.split(",") if x.strip()]

    raise TypeError(
        f"Cannot parse list from cell value: {cell}"
    )


class CourseDataLoader:

    REQUIRED_COLUMNS = {
        "课程",
        "课程类型",
        "子序",
        "前提课程",
        "总课时数",
        "单次课时",
        "每周次数",
        "班级",
        "人数",
        "教师",
        "教室类型",
        "偏好日期",
        "禁止日期",
        "偏好起始节次",
        "禁止起始节次",
        "偏好具体时间",
        "禁止具体时间",
        "要求起始结束周",
        "要求起始周",
        "要求结束周",
    }

    def __init__(self, filepath: str | os.PathLike | pd.DataFrame):

        self.filepath = filepath

        self.df = filepath if isinstance(filepath, pd.DataFrame) else self._load_dataframe(filepath)

        self._check_columns()

    def _load_dataframe(self, filepath):

        ext = os.path.splitext(filepath)[1].lower()

        # ---------- Excel ----------
        if ext in [".xlsx", ".xls"]:

            return pd.read_excel(filepath)

        # ---------- CSV ----------
        elif ext == ".csv":

            try:
                return pd.read_csv(filepath, encoding="utf-8")

            except UnicodeDecodeError:

                try:
                    return pd.read_csv(filepath, encoding="utf-8-sig")

                except UnicodeDecodeError:

                    return pd.read_csv(filepath, encoding="gbk")

        else:

            raise ValueError(
                f"Unsupported file format: {ext}"
            )

    def _check_columns(self):

        missing = self.REQUIRED_COLUMNS - set(self.df.columns)

        if missing:
            raise KeyError(
                f"Missing required columns: {missing}"
            )

    def load(self) -> List[CourseTemplate]:

        templates: List[CourseTemplate] = []

        group_counter = {}

        for idx, row in self.df.iterrows():

            try:
                required_week_range = row.get(
                    "要求起始结束周"
                )

                if pd.isna(required_week_range):
                    required_week_range = None
                else:
                    required_week_range = str(
                        required_week_range
                    ).strip()

                required_start_week = parse_optional_int(
                    row.get("要求起始周")
                )

                required_end_week = parse_optional_int(
                    row.get("要求结束周")
                )

                # 校历第 2 周对应教学第 1 周，与实训周的换算一致。
                if required_start_week is not None:
                    required_start_week -= 1

                if required_end_week is not None:
                    required_end_week -= 1

                course_name = str(row["课程"]).strip()

                class_names = parse_list(row["班级"])

                teacher_names = parse_list(row["教师"])

                group_id = f"{course_name}_{'_'.join(class_names)}"

                sessions_per_week = parse_int(row["每周次数"])

                order = parse_optional_int(row["子序"])

                total_hours = parse_int(row["总课时数"])

                course_types = parse_list(row["课程类型"])

                course_rooms = parse_int_sequence(row["教室类型"])
                teaching_class = row.get("教学班")
                main_teaching_class = row.get("主教学班")

                base_kwargs = dict(
                    group_id=group_id,
                    course_group_id=course_name,
                    subtype=None,
                    order=order,
                    prerequisite=parse_list(row["前提课程"]),
                    total_hours=total_hours,
                    class_names=class_names,
                    teacher_names=teacher_names,
                    student_count=parse_int(row["人数"]),
                    session_length=parse_int(row["单次课时"]),
                    course_rooms=course_rooms,
                    sessions_per_week=sessions_per_week,
                    preferred_days=parse_int_list(row["偏好日期"]),
                    forbidden_days=parse_int_list(row["禁止日期"]),
                    preferred_slots=parse_int_list(row["偏好起始节次"]),
                    forbidden_slots=parse_int_list(row["禁止起始节次"]),
                    preferred_days_slots=parse_day_slot_pairs(
                        row["偏好具体时间"]
                    ),
                    forbidden_days_slots=parse_day_slot_pairs(
                        row["禁止具体时间"]
                    ),
                    required_start_week=required_start_week,
                    required_end_week=required_end_week,
                    required_week_range=required_week_range,
                    teaching_class=(
                        None if pd.isna(teaching_class) else str(teaching_class).strip() or None
                    ),
                    main_teaching_class=(
                        None if pd.isna(main_teaching_class) else str(main_teaching_class).strip() or None
                    ),
                )
                
                if group_id not in group_counter:
                    group_counter[group_id] = 0

                for _ in range(sessions_per_week):

                    group_counter[group_id] += 1

                    session_name = (
                        f"{course_name}#"
                        f"{group_counter[group_id]}"
                    )
                    
                    tpl = CourseTemplate(
                        name=session_name,
                        course_types=course_types,
                        **base_kwargs
                    )

                    templates.append(tpl)

            except Exception as e:

                raise ValueError(
                    f"Error parsing row {idx}: {e}"
                )

        return templates
