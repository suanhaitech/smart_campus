from collections import defaultdict
from typing import List

from src.course_scheduling.course_template import CourseTemplate
from src.course_scheduling.scheduling_unit import SchedulingUnit


class CourseUnitBuilder:

    def __init__(self, templates: List[CourseTemplate]):

        self.templates = templates
        self.n = len(templates)

    def _group_sessions(self):

        groups = defaultdict(list)

        for i, tpl in enumerate(self.templates):

            key = (
                tpl.course_group_id,
                tuple(sorted(tpl.class_names)),
            )

            groups[key].append(i)

        return groups

    def _build_units(self, groups) -> List[SchedulingUnit]:

        units: List[SchedulingUnit] = []

        for unit_id, (key, session_ids) in enumerate(groups.items()):

            # Unpack key
            course_group_id, class_names = key

            # Collect templates
            tpls = [self.templates[i] for i in session_ids]

            # ---------- Session durations ----------
            # Convert raw session length into scheduling slot units
            session_durations = [
                tpl.session_length
                for tpl in tpls
            ]

            # ---------- Week interval ----------
            start_week = min(tpl.start_week for tpl in tpls)
            end_week = max(tpl.end_week for tpl in tpls)

            # ---------- Sessions per week ----------
            spw = max(tpl.sessions_per_week for tpl in tpls)

            # ---------- Classes ----------
            class_set = set()
            for tpl in tpls:
                class_set.update(tpl.class_names)
            class_list = sorted(class_set)

            # ---------- Teachers ----------
            teacher_set = set()
            for tpl in tpls:
                teacher_set.update(tpl.teacher_names)
            teacher_list = sorted(teacher_set)

            session_teacher_ids = [
                list(tpl.teacher_names)
                for tpl in tpls
            ]

            # ---------- Room types ----------
            room_set = set()
            for tpl in tpls:
                room_set.update(tpl.course_rooms)

            room_types = sorted(room_set)

            session_room_types = [
                list(tpl.course_rooms)
                for tpl in tpls
            ]

            # ---------- Session types ----------
            session_types = [
                list(tpl.course_types)
                for tpl in tpls
            ]

            # ---------- Construct unit ----------
            unit = SchedulingUnit(
                unit_id=unit_id,
                course_group_id=course_group_id,

                session_ids=session_ids,

                sessions_per_week=spw,
                session_durations=session_durations,
                start_week=start_week,
                end_week=end_week,

                class_ids=class_list,
                teacher_ids=teacher_list,
                room_types=room_types,

                session_teacher_ids=session_teacher_ids,
                session_room_types=session_room_types,
                session_types=session_types
            )

            units.append(unit)

        return units

    def build(self) -> List[SchedulingUnit]:

        groups = self._group_sessions()

        units = self._build_units(groups)
        
        return units
