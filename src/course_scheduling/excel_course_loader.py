import pandas as pd
from typing import List
from course_template import CourseTemplate


def parse_optional_int(cell):
    """
    Parse an optional integer value from a spreadsheet cell.

    Supported formats:
        - NaN → None
        - Integer → returned directly
        - Integer-valued float → converted to int

    Parameters:
        cell (Any):
            Raw cell value.

    Returns:
        Optional[int]:
            Parsed integer or None.

    Raises:
        TypeError:
            If the value is not a valid integer representation.
    """

    if pd.isna(cell):
        return None
    if isinstance(cell, float) and cell.is_integer():
        return int(cell)
    if isinstance(cell, int):
        return cell
    raise TypeError(f"Invalid integer: {cell}")


def parse_day_slot_pairs(cell, zero_based: bool = True):
    """
    Parse a spreadsheet cell into (day, slot) pairs.

    Expected format:
        "day-slot" separated by delimiters.

    Example:
        "2-5、4-3"

    Processing steps:
        - Normalize delimiters (Chinese / English)
        - Split into items
        - Parse integers
        - Optionally convert to zero-based indexing

    Parameters:
        cell (Any):
            Raw cell value.

        zero_based (bool, optional):
            Convert to zero-based indexing if True.

    Returns:
        List[Tuple[int, int]]:
            Parsed (day, slot) pairs.

    Raises:
        TypeError:
            If format or values are invalid.
    """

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
                f"Invalid day-slot format: {item}, expected 'day-slot'"
            )

        d_str, s_str = item.split("-", 1)

        try:
            d = int(d_str)
            s = int(s_str)
        except ValueError:
            raise TypeError(
                f"Invalid integers in day-slot pair: {item}"
            )

        if zero_based:
            d -= 1
            s -= 1

        pairs.append((d, s))

    return pairs


def parse_int_list(cell, zero_based: bool = True):
    """
    Parse a spreadsheet cell into a list of integers.

    Supported formats:
        - NaN → None
        - Integer
        - Integer-valued float
        - Delimited string

    Processing:
        - Normalize delimiters
        - Convert to integers
        - Optionally shift to zero-based indexing

    Parameters:
        cell (Any):
            Raw cell value.

        zero_based (bool, optional):
            Convert values to zero-based indexing.

    Returns:
        Optional[List[int]]:
            Parsed integer list or None.

    Raises:
        TypeError:
            If parsing fails.
    """

    if pd.isna(cell):
        return None

    if isinstance(cell, int):
        values = [cell]

    elif isinstance(cell, float):
        if cell.is_integer():
            values = [int(cell)]
        else:
            raise TypeError(
                f"Non-integer float in cell: {cell}"
            )

    elif isinstance(cell, str):
        normalized = (
            cell
            .replace("；", ",")
            .replace(";", ",")
            .replace("，", ",")
            .replace("、", ",")
        )

        items = [x.strip() for x in normalized.split(",") if x.strip()]

        try:
            values = [int(x) for x in items]
        except ValueError:
            raise TypeError(
                f"Invalid integer list: {cell}"
            )

    else:
        raise TypeError(
            f"Cannot parse integer list from cell: {cell}"
        )

    if zero_based:
        values = [v - 1 for v in values]

    return values


def parse_list(cell) -> List[str]:
    """
    Parse a spreadsheet cell into a list of strings.

    Supported delimiters:
        ',', '，', ';', '；', '、'

    Parameters:
        cell (Any):
            Raw cell value.

    Returns:
        List[str]:
            Parsed string list.

    Raises:
        TypeError:
            If input cannot be parsed.
    """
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

    raise TypeError(f"Cannot parse list from cell value: {cell}")


class ExcelCourseLoader:
    """
    Load and transform Excel-based course data into CourseTemplate objects.

    This class represents the data ingestion layer of the system.

    Responsibilities:
        - Read Excel data
        - Validate schema consistency
        - Parse heterogeneous cell formats
        - Normalize raw data
        - Construct CourseTemplate instances

    Key design principle:
        This is the only component aware of spreadsheet-specific formats.

    Output:
        Clean, validated, and normalized CourseTemplate objects
        ready for downstream processing (graph building, scheduling, optimization).

    Attributes:
        filepath (str):
            Path to Excel file.

        df (DataFrame):
            Loaded tabular data.

    Methods:
        load():
            Parse and convert all rows into CourseTemplate objects.
    """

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
        "禁止具体时间"
    }

    def __init__(self, filepath: str):
        """
        Initialize the loader.

        Parameters:
            filepath (str):
                Excel file path.
        """
        self.filepath = filepath
        self.df = pd.read_excel(filepath)

        self._check_columns()

    def _check_columns(self):
        """
        Validate required columns.

        Raises:
            KeyError:
                If any required column is missing.
        """
        missing = self.REQUIRED_COLUMNS - set(self.df.columns)
        if missing:
            raise KeyError(
                f"Missing required columns in Excel file: {missing}"
            )

    def load(self) -> List[CourseTemplate]:
        """
        Parse Excel rows into CourseTemplate objects.

        Logic:
            - Generate group identifiers
            - Determine subtype (sequential / parallel)
            - Expand sessions if needed
            - Normalize all fields

        Returns:
            List[CourseTemplate]:
                Parsed course templates.

        Raises:
            ValueError:
                If any row is invalid.
        """
        templates: List[CourseTemplate] = []

        group_counter = {}

        for idx, row in self.df.iterrows():

            try:
                course_name = str(row["课程"]).strip()
                class_names = parse_list(row["班级"])
                teacher_names = parse_list(row["教师"])

                group_id = f"{course_name}_{'_'.join(class_names)}"
                sessions_per_week = int(row["每周次数"])
                order = parse_optional_int(row["子序"])

                if sessions_per_week > 1:
                    order = None 

                total_hours = int(row["总课时数"])
                course_type = str(row["课程类型"]).strip()

                base_kwargs = dict(
                    group_id=group_id,
                    course_group_id=course_name,
                    subtype="sequential" if order is not None else "parallel",
                    order=order,
                    prerequisite=parse_list(row["前提课程"]),
                    total_hours=total_hours,
                    class_names=class_names,
                    teacher_names=teacher_names,
                    student_count=int(row["人数"]),
                    session_length=int(row["单次课时"]),
                    course_room=int(row["教室类型"]),
                    sessions_per_week=sessions_per_week,
                    preferred_days=parse_int_list(row["偏好日期"]),
                    forbidden_days=parse_int_list(row["禁止日期"]),
                    preferred_slots=parse_int_list(row["偏好起始节次"]),
                    forbidden_slots=parse_int_list(row["禁止起始节次"]),
                    preferred_days_slots=parse_day_slot_pairs(row["偏好具体时间"]),
                    forbidden_days_slots=parse_day_slot_pairs(row["禁止具体时间"]),
                )

                if group_id not in group_counter:
                    group_counter[group_id] = 0

                # ---------- Sequential ----------
                if order is not None:

                    group_counter[group_id] += 1
                    session_name = f"{course_name}#{group_counter[group_id]}"

                    tpl = CourseTemplate(
                        name=session_name,
                        course_type=course_type,
                        **base_kwargs
                    )

                    templates.append(tpl)

                # ---------- Parallel expansion ----------
                else:

                    for _ in range(sessions_per_week):

                        group_counter[group_id] += 1
                        session_name = f"{course_name}#{group_counter[group_id]}"

                        tpl = CourseTemplate(
                            name=session_name,
                            course_type=course_type,
                            **base_kwargs
                        )

                        templates.append(tpl)

            except Exception as e:
                raise ValueError(
                    f"Error parsing row {idx}: {e}"
                )

        return templates