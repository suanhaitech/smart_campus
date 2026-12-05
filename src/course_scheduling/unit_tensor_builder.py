from typing import List, Dict
from collections import OrderedDict
from fealpy.backend import backend_manager as bm

from src.course_scheduling.scheduling_unit import SchedulingUnit
from src.course_scheduling.course_template import CourseTemplate


class UnitTensorBuilder:


    def __init__(self, units: List[SchedulingUnit], templates: List[CourseTemplate]):

        self.units = units
        self.templates = templates

        self.n_unit = len(units)

    # ==================================================
    # Build ID mappings (class / teacher)
    # ==================================================
    def build_class_ids(self) -> Dict[str, int]:

        names = OrderedDict()
        for u in self.units:
            for c in u.class_ids:
                if c not in names:
                    names[c] = len(names)
        return names

    def build_teacher_ids(self) -> Dict[str, int]:

        names = OrderedDict()
        for u in self.units:
            for t in u.teacher_ids:
                if t not in names:
                    names[t] = len(names)
        return names

    # ==================================================
    # Core tensors
    # ==================================================
    def build_unit_class(self, class_ids):

        mat = bm.zeros((self.n_unit, len(class_ids)), dtype=bm.int32)

        for i, u in enumerate(self.units):
            for cname in u.class_ids:
                mat[i, class_ids[cname]] = 1

        return mat

    def build_unit_teacher(self, teacher_ids):

        mat = bm.zeros((self.n_unit, len(teacher_ids)), dtype=bm.int32)

        for i, u in enumerate(self.units):
            for tname in u.teacher_ids:
                mat[i, teacher_ids[tname]] = 1

        return mat

    def build_unit_sessions_per_week(self):

        vec = bm.zeros(self.n_unit, dtype=bm.int32)

        for i, u in enumerate(self.units):
            vec[i] = u.sessions_per_week

        return vec

    def build_unit_room(self):

        # infer number of room types from course templates
        room_set = set()

        for tpl in self.templates:

            room_set.update(
                tpl.course_rooms
            )

        num_room_types = (
            max(room_set) + 1
            if room_set
            else 0
        )

        mat = bm.zeros((self.n_unit, num_room_types), dtype=bm.int32)

        for i, u in enumerate(self.units):
            for room_type in u.room_types:
                mat[i, room_type] = 1

        return mat

    def build_unit_weeks(self):

        start = bm.zeros(self.n_unit, dtype=bm.int32)
        end = bm.zeros(self.n_unit, dtype=bm.int32)

        for i, u in enumerate(self.units):
            start[i] = u.start_week
            end[i] = u.end_week

        return start, end

    # ==================================================
    # Build all
    # ==================================================
    def build(self):

        # ---- index mappings ----
        class_ids = self.build_class_ids()
        teacher_ids = self.build_teacher_ids()

        # ---- relation matrices ----
        unit_class = self.build_unit_class(class_ids)
        unit_teacher = self.build_unit_teacher(teacher_ids)

        # ---- unit attributes ----
        unit_session_durations = [u.session_durations for u in self.units]
        unit_spw = self.build_unit_sessions_per_week()
        unit_room = self.build_unit_room()

        start_week, end_week = self.build_unit_weeks()

        return dict(
            unit_class=unit_class,
            unit_teacher=unit_teacher,
            unit_session_durations=unit_session_durations,
            unit_sessions_per_week=unit_spw,
            unit_room=unit_room,
            start_week=start_week,
            end_week=end_week,
            class_ids=class_ids,
            teacher_ids=teacher_ids
        )
