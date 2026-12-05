from dataclasses import dataclass
from typing import Dict, List, Optional
from fealpy.backend import TensorLike
import pandas as pd

@dataclass
class TimetableProblem:

    n_course: int
    n_class: int
    n_teacher: int

    weeks: int
    days_per_week: int
    slots_per_day: int

    class_ids: Dict[str, int]
    teacher_ids: Dict[str, int]

    unit_class: TensorLike

    unit_teacher: TensorLike

    unit_room: TensorLike

    room_metadata: Dict[int, str]

    course_student_count: TensorLike

    unit_start_week: TensorLike

    unit_end_week: TensorLike

    unit_sessions_per_week: TensorLike

    unit_session_durations: List[int]

    num_rooms: TensorLike

    preferred_time: TensorLike

    forbidden_time: TensorLike

    global_forbidden_time: TensorLike

    session_of_block: TensorLike

    session_teacher: TensorLike

    session_class: TensorLike

    session_rooms: List[List[int]]

    session_start_week: TensorLike

    session_end_week: TensorLike

    session_duration: TensorLike

    session_spw: TensorLike

    session_order: TensorLike

    session_has_order: TensorLike

    session_types: List[List[int]]

    session_repeat_group: TensorLike

    session_repeat_index: TensorLike

    session_repeat_count: TensorLike

    session_student_count: TensorLike

    session_blocked_week_mask: TensorLike

    teacher_task_template_df: Optional[pd.DataFrame] = None

    teacher_task_template_file: str = ""

    # ==========================================================
    # Utility
    # ==========================================================
    def __str__(self) -> str:

        return (
            f"TimetableProblem Summary:\n"
            f"  Courses:          {self.n_course}\n"
            f"  Sessions:         {self.session_of_block.shape[0]}\n"
            f"  Classes:          {self.n_class}\n"
            f"  Teachers:         {self.n_teacher}\n"
            f"  Time Schedule:    {self.weeks} weeks, {self.days_per_week} days/week, {self.slots_per_day} slots/day\n"
            f"  Sessions/Week:    {self.unit_sessions_per_week}\n"
            f"  Room Resources:   {self.num_rooms}\n"
            f"  Data Device:      {getattr(self.unit_class, 'device', 'cpu')}"
        )