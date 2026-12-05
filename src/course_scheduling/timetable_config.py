from dataclasses import dataclass
from typing import List, Tuple, Optional
from fealpy.backend import TensorLike


@dataclass
class TimetableConfig:
    """
    Global configuration for the timetable optimization problem.

    This class defines the global scheduling horizon and optional
    high-level constraints that apply across all courses.

    It is typically used by DatasetBuilder to:
        - Define the time discretization
        - Provide global constraints (e.g., unavailable time slots)
        - Optionally specify room-type requirements per course

    Attributes:
        weeks (int):
            Total number of weeks in the scheduling horizon.

        days_per_week (int):
            Number of teaching days per week.

        slots_per_day (int):
            Number of discrete time slots per day.

        course_room (Optional[TensorLike]):
            Optional predefined mapping from course to room type.

            If provided:
                course_room[i] = k means course i requires room type k.

            If None:
                Room types may be inferred or assigned later.

            Shape: (num_courses,)

        global_forbidden (Optional[List[Tuple[int, int]]]):
            List of globally forbidden time slots.

            Each element is a tuple:
                (day, slot)

            where:
                - day ∈ [0, days_per_week-1]
                - slot ∈ [0, slots_per_day-1]

            These time slots are unavailable for all courses.

            Internally, they are typically mapped to a flattened
            time index using:

                t = day * slots_per_day + slot

            Example:
                [(0, 0), (2, 3)] → forbid Monday 1st slot, Wednesday 4th slot
    """
    weeks: int
    days_per_week: int
    slots_per_day: int

    # optional course-room mapping
    course_room: Optional[TensorLike] = None

    # global forbidden time slots
    # format: [(day, slot), ...]  (0-based)
    global_forbidden: Optional[List[Tuple[int, int]]] = None