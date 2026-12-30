from dataclasses import dataclass
from typing import Dict, List, Optional
from fealpy.backend import backend_manager as bm
from fealpy.backend import TensorLike


@dataclass(frozen=True)
class TimetableOptions:
    
    templates: list

    start_week: TensorLike
    end_week: TensorLike

    unit_class: TensorLike

    unit_duration: TensorLike

    room_metadata: Dict[int, str]

    weeks: int
    days_per_week: int
    slots_per_day: int


    num_classes: int
    num_teachers: int

    num_rooms: TensorLike

    forbidden_time: TensorLike
    preferred_time: TensorLike
    global_forbidden_time: TensorLike

    spw: TensorLike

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
    fixed_courses: Optional[list] = None


    w_conflict: float = 1000.0
    w_room_capacity_conflict: float = 10.0
    w_teacher_conflict: float = 10.0
    w_class_conflict: float = 10.0
    w_forbidden: float = 10.0
    w_preferred: float = 10.0


    course_id: Optional[TensorLike] = None
    unit_teacher: Optional[TensorLike] = None
    unit_room: Optional[TensorLike] = None

    unit_of_var: Optional[TensorLike] = None
    session_k_of_var: Optional[TensorLike] = None

    problem: Optional[object] = None

    include_preferences: bool = True

    def __post_init__(self):

        # ---------- block-level ----------
        if self.course_id is not None:
            assert self.unit_class.shape[0] == len(self.course_id)

            if self.unit_teacher is not None:
                assert self.unit_teacher.shape[0] == len(self.course_id)

            if self.course_duration is not None:
                assert self.course_duration.shape[0] == len(self.course_id)

            assert self.start_week.shape == self.end_week.shape
            assert (self.start_week <= self.end_week).all()

        # ---------- time masks ----------
        T = self.days_per_week * self.slots_per_day

        assert self.forbidden_time.shape[1] == T
        assert self.preferred_time.shape[1] == T

        # ---------- session-level ----------
        n_session = self.session_of_block.shape[0]

        assert (self.session_of_block >= 0).all()
        assert (self.session_of_block < self.unit_class.shape[0]).all()

        assert self.session_teacher.shape[0] == n_session
        assert self.session_class.shape[0] == n_session

        assert (self.session_teacher.sum(axis=1) > 0).all()
        assert (self.session_class.sum(axis=1) > 0).all()

        assert all(len(rooms) > 0 for rooms in self.session_rooms)

        assert len(self.session_rooms) == n_session
        assert all(len(x) > 0 for x in self.session_rooms)

        assert len(self.session_types) == n_session
        assert all(len(x) > 0 for x in self.session_types)

        assert self.session_start_week.shape[0] == n_session
        assert self.session_end_week.shape[0] == n_session
        assert (self.session_start_week <= self.session_end_week).all()

        assert self.session_duration.shape[0] == n_session
        assert (self.session_duration > 0).all()
