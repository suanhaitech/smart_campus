from dataclasses import dataclass
from typing import List

@dataclass
class SchedulingUnit:

    # Identity
    unit_id: int
    course_group_id: str

    # Structural grouping
    session_ids: List[int]

    # Time structure
    sessions_per_week: int
    session_durations: List[int]
    start_week: int
    end_week: int

    # Resource requirements
    class_ids: List[int]
    teacher_ids: List[int]
    room_types: List[int]

    # Meta information
    # session_types: List[str]
    session_types: List[List[str]]
    session_teacher_ids: List[List[int]]
    session_room_types: List[List[int]]

    def __str__(self):

        return (
            f"SchedulingUnit(id={self.unit_id}, "
            f"course={self.course_group_id}, "
            f"sessions={self.session_ids}, "
            f"spw={self.sessions_per_week}, "
            f"weeks=({self.start_week}-{self.end_week}))"
        )