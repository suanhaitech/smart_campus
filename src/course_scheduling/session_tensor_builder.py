from fealpy.backend import backend_manager as bm
from collections import defaultdict

class SessionTensorBuilder:

    def __init__(self, templates, units, teacher_ids, class_ids, weeks):

        self.templates = templates
        self.units = units
        self.teacher_ids = teacher_ids
        self.class_ids = class_ids
        self.weeks = weeks  
        self.num_sessions = len(templates)
        self.num_teachers = len(teacher_ids)
        self.num_classes = len(class_ids)

    def build(self):

        # ==================================================
        # 1. session_of_block (core mapping)
        # ==================================================
        session_of_block = bm.zeros(self.num_sessions, dtype=bm.int32)

        for block_id, u in enumerate(self.units):
            for sid in u.session_ids:
                session_of_block[sid] = block_id

        # ==================================================
        # 2. session_teacher (incidence matrix)
        # ==================================================
        session_teacher = bm.zeros(
            (self.num_sessions, self.num_teachers),
            dtype=bm.int32
        )

        for i, tpl in enumerate(self.templates):
            for tname in tpl.teacher_names:
                tid = self.teacher_ids[tname]
                session_teacher[i, tid] = 1

        # ==================================================
        # 3. session_class (incidence matrix)
        # ==================================================

        session_class = bm.zeros(
            (self.num_sessions, self.num_classes),
            dtype=bm.int32
        )

        for i, tpl in enumerate(self.templates):
            for cname in tpl.class_names:
                cid = self.class_ids[cname]
                session_class[i, cid] = 1

        # ==================================================
        # 4. session_room (room type)
        # ==================================================
    
        session_rooms = [
            tpl.course_rooms
            for tpl in self.templates
        ]

        # ==================================================
        # 5. session weeks
        # ==================================================

        session_start_week = bm.array(
            [tpl.start_week for tpl in self.templates],
            dtype=bm.int32
        )

        session_end_week = bm.array(
            [tpl.end_week for tpl in self.templates],
            dtype=bm.int32
        )

        # ==================================================
        # 5.5 session_blocked_week_mask
        # ==================================================
        session_blocked_week_mask = bm.zeros(
            (self.num_sessions, self.weeks),
            dtype=bm.bool
        )

        for sid, tpl in enumerate(self.templates):

            for w in tpl.blocked_weeks:

                # blocked_weeks保存的是教学周1-based
                session_blocked_week_mask[
                    sid,
                    w - 1
                ] = True
                
        # ==================================================
        # 6. session_duration
        # ==================================================

        session_duration = []

        for tpl in self.templates:

            session_duration.append(tpl.session_length)

        session_duration = bm.array(session_duration, dtype=bm.int32)

        # ==================================================
        # 7. session_spw (sessions per week)
        # ==================================================
        session_spw = bm.array(
            [tpl.sessions_per_week for tpl in self.templates],
            dtype=bm.int32
        )

        # ==================================================
        # 7.5 repeat-group metadata
        # ==================================================

        repeat_groups = defaultdict(list)

        # --------------------------------------------------
        # build repeat groups
        # --------------------------------------------------

        for sid, tpl in enumerate(self.templates):
        
            repeat_key = (
                tpl.course_group_id,
                tuple(sorted(tpl.class_names)),
                tuple(sorted(tpl.teacher_names)),
                tuple(tpl.course_types)
            )

            repeat_groups[repeat_key].append(sid)

        # --------------------------------------------------
        # assign metadata
        # --------------------------------------------------

        repeat_group_arr = [0] * self.num_sessions
        repeat_index_arr = [0] * self.num_sessions
        repeat_count_arr = [1] * self.num_sessions

        for gid, (_, sids) in enumerate(repeat_groups.items()):

            sorted_sids = sorted(sids)

            repeat_count = len(sorted_sids)

            for idx, sid in enumerate(sorted_sids):

                repeat_group_arr[sid] = gid
                repeat_index_arr[sid] = idx
                repeat_count_arr[sid] = repeat_count

        session_repeat_group = bm.array(
            repeat_group_arr,
            dtype=bm.int32
        )

        session_repeat_index = bm.array(
            repeat_index_arr,
            dtype=bm.int32
        )

        session_repeat_count = bm.array(
            repeat_count_arr,
            dtype=bm.int32
        )

        # ==================================================
        # 8. session_order (precedence / sequence constraint)
        # ==================================================

        session_order = []
        session_has_order = []

        for tpl in self.templates:
            if tpl.order is not None:
                session_order.append(tpl.order - 1)   # convert to 0-based
                session_has_order.append(1)
            else:
                session_order.append(0)
                session_has_order.append(0)

        session_order = bm.array(session_order, dtype=bm.int32)
        session_has_order = bm.array(session_has_order, dtype=bm.int32)

        # ==================================================
        # 9. session_types (categorical encoding)
        # ==================================================
        unique_types = sorted(
            {
                t
                for tpl in self.templates
                for t in tpl.course_types
            }
        )

        type_map = {
            t: i
            for i, t in enumerate(unique_types)
        }

        id_to_type = {
            v: k
            for k, v in type_map.items()
        }

        session_types = []

        for tpl in self.templates:

            session_types.append(
                [
                    type_map[t]
                    for t in tpl.course_types
                ]
            )

        # ==================================================
        # 10. session_student_count
        # ==================================================

        session_student_count = bm.zeros(self.num_sessions, dtype=bm.int32)

        for sid, tpl in enumerate(self.templates):
        
            session_student_count[sid] = tpl.student_count

        # ==================================================
        # Return assembled tensors
        # ==================================================
        return dict(
            session_of_block=session_of_block,
            session_teacher=session_teacher,
            session_class=session_class,
            session_rooms=session_rooms,
            session_start_week=session_start_week,
            session_end_week=session_end_week,
            session_duration=session_duration,
            session_spw=session_spw,
            session_order=session_order,
            session_has_order=session_has_order,
            session_types=session_types,
            type_map=type_map,
            id_to_type=id_to_type,
            session_repeat_group=session_repeat_group,
            session_repeat_index=session_repeat_index,
            session_repeat_count=session_repeat_count,
            session_student_count=session_student_count,
            session_blocked_week_mask=session_blocked_week_mask
        )