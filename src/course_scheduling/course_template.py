from dataclasses import dataclass, field
from typing import List, Optional, Tuple

@dataclass
class CourseTemplate:
        
    name: str
    group_id: str
    course_group_id: str
    # course_type: str
    subtype: str
    order: Optional[int]
    prerequisite: List[str]
    class_names: List[str]
    teacher_names: List[str]
    student_count: int
    session_length: int
    # course_room: int
    total_hours: int
    sessions_per_week: int
    blocked_weeks: set[int] = field(
        default_factory=set
    )

    course_types: List[str] = field(
        default_factory=list
    )

    course_rooms: List[int] = field(
        default_factory=list
    )

    required_week_range: Optional[str] = None
    required_start_week: Optional[int] = None
    required_end_week: Optional[int] = None

    fixed_start_week: Optional[int] = None
    fixed_end_week: Optional[int] = None

    week_constraint_status: Optional[str] = None

    weighted_start: Optional[float] = None
    preferred_days: Optional[List[int]] = None
    forbidden_days: Optional[List[int]] = None
    preferred_slots: Optional[List[int]] = None
    forbidden_slots: Optional[List[int]] = None

    preferred_days_slots: Optional[List[Tuple[int, int]]] = None
    forbidden_days_slots: Optional[List[Tuple[int, int]]] = None

    teaching_class: Optional[str] = None
    main_teaching_class: Optional[str] = None

    def __post_init__(self):

        # ----------------------------
        # Basic validation
        # ----------------------------
        if self.session_length <= 0:
            raise ValueError(
                f"Course '{self.name}': session_length must be positive"
            )

        if self.student_count < 0:
            raise ValueError(
                f"Course '{self.name}': student_count must be non-negative"
            )

        if not self.class_names:
            raise ValueError(
                f"Course '{self.name}': class_names cannot be empty"
            )

        if not self.teacher_names:
            raise ValueError(
                f"Course '{self.name}': teacher_names cannot be empty"
            )
        
        if self.course_types and self.course_rooms:

            if len(self.course_types) != len(self.course_rooms):

                raise ValueError(
                    f"{self.name}: "
                    "course_types and course_rooms length mismatch"
                )

        # ----------------------------
        # Normalize preference lists
        # ----------------------------
        object.__setattr__(
            self,
            "preferred_days",
            self._validate_and_normalize(
                self.preferred_days,
                field_name="preferred_days"
            )
        )

        object.__setattr__(
            self,
            "forbidden_days",
            self._validate_and_normalize(
                self.forbidden_days,
                field_name="forbidden_days"
            )
        )

        object.__setattr__(
            self,
            "preferred_slots",
            self._validate_and_normalize(
                self.preferred_slots,
                field_name="preferred_slots"
            )
        )

        object.__setattr__(
            self,
            "forbidden_slots",
            self._validate_and_normalize(
                self.forbidden_slots,
                field_name="forbidden_slots"
            )
        )

        # ----------------------------
        # Preference conflict check
        # ----------------------------
        if self.preferred_days and self.forbidden_days:
            if set(self.preferred_days) & set(self.forbidden_days):
                raise ValueError(
                    f"Course '{self.name}': "
                    "preferred_days conflicts with forbidden_days"
                )

        if self.preferred_slots and self.forbidden_slots:
            if set(self.preferred_slots) & set(self.forbidden_slots):
                raise ValueError(
                    f"Course '{self.name}': "
                    "preferred_slots conflicts with forbidden_slots"
                )

        # ----------------------------
        # Normalize (day, slot) pairs
        # ----------------------------
        object.__setattr__(
            self,
            "preferred_days_slots",
            self._validate_day_slot_pairs(
                self.preferred_days_slots,
                field_name="preferred_days_slots"
            )
        )

        object.__setattr__(
            self,
            "forbidden_days_slots",
            self._validate_day_slot_pairs(
                self.forbidden_days_slots,
                field_name="forbidden_days_slots"
            )
        )

        # ----------------------------
        # Conflict check for (day, slot)
        # ----------------------------
        if self.preferred_days_slots and self.forbidden_days_slots:
            if set(self.preferred_days_slots) & set(self.forbidden_days_slots):
                raise ValueError(
                    f"Course '{self.name}': "
                    "preferred_days_slots conflicts with forbidden_days_slots"
                )

    def _validate_and_normalize(
        self,
        value: Optional[List[int]],
        field_name: str
    ) -> Tuple[int, ...]:
 

        if value is None:
            return tuple()

        if not isinstance(value, list):
            raise TypeError(
                f"Course '{self.name}': {field_name} must be List[int]"
            )

        if not all(isinstance(v, int) for v in value):
            raise TypeError(
                f"Course '{self.name}': "
                f"{field_name} must contain integers only"
            )

        if not all(v >= 0 for v in value):
            raise ValueError(
                f"Course '{self.name}': "
                f"{field_name} must contain non-negative integers"
            )

        return tuple(sorted(set(value)))

    def _validate_day_slot_pairs(
        self,
        value: Optional[List[Tuple[int, int]]],
        field_name: str
    ) -> Tuple[Tuple[int, int], ...]:


        if value is None:
            return tuple()

        if not isinstance(value, list):
            raise TypeError(
                f"Course '{self.name}': {field_name} must be List[Tuple[int,int]]"
            )

        normalized = []

        for item in value:
            if not isinstance(item, tuple) or len(item) != 2:
                raise TypeError(
                    f"Course '{self.name}': "
                    f"{field_name} must contain (day, slot) tuples"
                )

            d, s = item

            if not isinstance(d, int) or not isinstance(s, int):
                raise TypeError(
                    f"Course '{self.name}': "
                    f"{field_name} values must be integers"
                )

            if d < 0 or s < 0:
                raise ValueError(
                    f"Course '{self.name}': "
                    f"{field_name} values must be non-negative"
                )

            normalized.append((d, s))

        return tuple(sorted(set(normalized)))
