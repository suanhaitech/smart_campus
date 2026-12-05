from dataclasses import dataclass

@dataclass
class FixedCourseTemplate:

    course_name: str

    class_ids: list[int]
    class_names: list[str]

    total_students: int

    teacher_name: str

    start_week: int
    end_week: int

    fixed_day: int
    fixed_slot: int

    duration: int
    sessions_per_week: int

    course_type: str

    priority: int

    room_type: int = 0

    is_fixed: bool = True