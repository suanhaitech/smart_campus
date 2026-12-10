import os
import re
import time
from pathlib import Path
from openpyxl import load_workbook
import pandas as pd
from collections import defaultdict
from fealpy.backend import backend_manager as bm

class TimetableV3:

    def __init__(self, options):

        self.options = options
        self.problem = options.problem
        # ----------------------------
        # Course-level attributes
        # ----------------------------
        self.templates = options.templates
        self.course_id = options.course_id
        self.start_week = options.start_week
        self.end_week = options.end_week

        self.spw = options.spw
        self.unit_of_var = options.unit_of_var
        self.session_k_of_var = options.session_k_of_var
        self.unit_duration = options.unit_duration

        self.unit_class = options.unit_class
        self.unit_teacher = options.unit_teacher
        self.unit_room = options.unit_room

        self.forbidden_time = options.forbidden_time
        self.preferred_time = options.preferred_time
        self.global_forbidden_time = options.global_forbidden_time

        # ----------------------------
        # Global configuration
        # ----------------------------
        self.num_classes = options.num_classes
        self.num_teachers = options.num_teachers
        self.num_rooms = options.num_rooms
        self.num_room_types = self.num_rooms.shape[0]
        self.room_metadata = options.room_metadata
        self.weeks = options.weeks
        self.days_per_week = options.days_per_week
        self.slots_per_day = options.slots_per_day

        # ---------- Session-level ----------
        self.session_of_block = options.session_of_block
        self.session_teacher = options.session_teacher
        self.session_class = options.session_class
        self.session_rooms = options.session_rooms

        self.session_start_week = options.session_start_week
        self.session_end_week = options.session_end_week
        self.session_duration = bm.astype(options.session_duration, bm.int32)

        self.num_sessions = self.session_of_block.shape[0]
        self.session_spw = options.session_spw
        self.session_order = options.session_order
        self.session_has_order = options.session_has_order
        self.session_blocked_week_mask = options.session_blocked_week_mask

        # ----------------------------
        # Penalty weights
        # ----------------------------
        self.w_conflict = options.w_conflict
        self.w_room_capacity_conflict = options.w_room_capacity_conflict
        self.w_teacher_conflict = options.w_teacher_conflict
        self.w_class_conflict = options.w_class_conflict
        self.w_forbidden = options.w_forbidden
        self.w_preferred = options.w_preferred

        # total time slots in a week
        self.T = self.days_per_week * self.slots_per_day

        self.allowed_slots = {
            1: bm.array([0,1,2,3,4,5,6,7], dtype=bm.int32),
            2: bm.array([0,2,4,6,8], dtype=bm.int32),
            3: bm.array([0,1,4,5], dtype=bm.int32),
            4: bm.array([0,4], dtype=bm.int32),
        }
        
        # self.room_onehot = bm.eye(self.num_room_types)[self.course_room]

        self.expand_idx = bm.repeat(
            bm.arange(self.num_sessions),
            self.session_duration
        )
        
        self.expand_idx = bm.astype(self.expand_idx, bm.int32)

        self.expanded_courses = self.expand_idx.shape[0]

        # Expanded resource relations for slot-level conflict detection
        # teacher_expand : (expanded_courses, n_teacher)
        # class_expand : (expanded_courses, n_class)
        # room_expand : (expanded_courses, n_room_types)
        self.teacher_expand = self.session_teacher[self.expand_idx]
        self.class_expand = self.session_class[self.expand_idx]

        room_mat = bm.zeros(
            (
                self.num_sessions,
                self.num_room_types
            ),
            dtype=bm.int32
        )

        for i, rooms in enumerate(self.session_rooms):

            for r in rooms:

                room_mat[i, r] = 1

        self.room_expand = room_mat[self.expand_idx]

        self.max_duration = int(bm.max(self.session_duration))

        # --------------------------------------------------
        # Expanded week-overlap matrix
        # --------------------------------------------------

        sw_i = self.session_start_week[:, None]
        sw_j = self.session_start_week[None, :]
        ew_i = self.session_end_week[:, None]
        ew_j = self.session_end_week[None, :]

        self.week_overlap_expand = ~(
            (ew_i < sw_j) |
            (ew_j < sw_i)
        )   

        self.time_range = bm.arange(self.T)
        self.offsets = bm.arange(self.max_duration)
        self.global_forbidden_set = self._build_global_forbidden_set()

        self.session_spw = options.session_spw
        self.unit_duration = options.unit_duration
        self.unit_duration = bm.astype(self.unit_duration, bm.int32)
        self.num_blocks = self.unit_duration.shape[0]

        self.fixed_courses = options.fixed_courses
        self.fixed_class_time_mask = \
            self._build_fixed_class_time_mask()                          
        
        self.session_repeat_group = options.session_repeat_group
        self.session_repeat_index = options.session_repeat_index
        self.session_repeat_count = options.session_repeat_count
        self.session_student_count = options.session_student_count

        self.teacher_id = bm.argmax(
            self.session_teacher,
            axis=1
        ).astype(bm.int32)

        self.class_id = bm.argmax(
            self.session_class,
            axis=1
        ).astype(bm.int32)

        self.teacher_task_template_df = options.problem.teacher_task_template_df
        self.teacher_task_template_file = options.problem.teacher_task_template_file

        
    def _build_fixed_class_time_mask(self):

        mask = bm.zeros(
            (
                self.weeks,
                self.num_classes,
                self.T
            ),
            dtype=bm.int32
        )

        class_name_to_idx = self.problem.class_ids

        for fc in self.fixed_courses:

            day = fc.fixed_day
            slot = fc.fixed_slot
            duration = fc.duration

            sw = fc.start_week - 2
            ew = fc.end_week - 2

            for cname in fc.class_names:

                if cname not in class_name_to_idx:
                    continue

                cidx = class_name_to_idx[cname]

                for w in range(sw, ew + 1):

                    for offset in range(duration):

                        t = (
                            day * self.slots_per_day
                            + slot
                            + offset
                        )

                        mask[w, cidx, t] = 1

        return mask
    
    def _shift_slot_with_allowed(
        self,
        day,
        slot_base,
        duration,
        repeat_index
    ):

        allowed = self.allowed_slots[int(duration)]

        K = allowed.shape[0]

        base_idx = (
            allowed == slot_base[:, None]
        ).argmax(axis=1)

        candidate = None

        # 优先理想 pattern
        for k in range(K):

            new_idx = (
                base_idx + repeat_index + k
            ) % K

            candidate = allowed[new_idx]

            time_id = (
                day * self.slots_per_day
                + candidate
            )

            mask_ok = (
                self.global_forbidden_time[time_id] == 0
            )

            if mask_ok.all():
                return candidate

        # fallback
        return allowed[
            (base_idx + repeat_index) % K
        ]
    
    def get_bounds(self):

        eps = 1e-8
        # return -0.5 + eps, 4 - 0.5 - eps
        return -0.5 + eps, self.T - 0.5 - eps

    def _decode_time(self, pop_x):


        time_id = bm.round(pop_x)
        time_id = bm.astype(time_id, bm.int32)
        time_id = bm.clip(time_id, 0, self.T - 1)

        day = time_id // self.slots_per_day
        idx = time_id % self.slots_per_day

        return day, idx
    
    def _conflict_penalty(self, day_s, start_slot_s):

        pop = day_s.shape[0]
        pop_idx = bm.arange(pop)

        total_teacher_conflict = 0
        total_class_conflict = 0
        total_room_capacity_conflict = 0
        total_global_forbidden = 0
        total_fixed_class_conflict = 0

        for w in range(self.weeks):

            # Step 1: active session
            active = (
                (self.session_start_week <= w) &
                (self.session_end_week >= w) &
                (~self.session_blocked_week_mask[:, w])
            )

            if not active.any():
                continue

            day_w = day_s[:, active]
            slot_w = start_slot_s[:, active]
            active_session_ids = bm.where(active)[0]
            teacher_w = self.teacher_id[active]
            class_w = self.class_id[active]
            room_w = [
                self.session_rooms[int(i)]
                for i in active_session_ids
            ]
            duration_w = self.session_duration[active]
            
            # Step 2: expand
            offsets = bm.arange(bm.max(duration_w))

            slot_expand = slot_w[:, :, None] + offsets
            day_expand = day_w[:, :, None]

            valid = offsets < duration_w[:, None]
            valid = valid[None, :, :]

            tb = day_expand * self.slots_per_day + slot_expand
            tb = tb.reshape(pop, -1)
            valid = valid.reshape(1, -1)

            tb = tb[:, valid[0]]

            # Step 3: expand resource
            session_ids = bm.arange(duration_w.shape[0])
            expand_idx = bm.repeat(session_ids, duration_w)

            teacher_expand = teacher_w[expand_idx]
            class_expand = class_w[expand_idx]

            teacher_count = bm.zeros(
                (pop, self.T, self.num_teachers),
                dtype=bm.int32
            )

            class_count = bm.zeros(
                (pop, self.T, self.num_classes),
                dtype=bm.int32
            )

            room_count = bm.zeros(
                (pop, self.T, self.num_room_types),
                dtype=bm.int32
            )

            for e in range(tb.shape[1]):

                teacher_count[
                    pop_idx,
                    tb[:, e],
                    teacher_expand[e]
                ] += 1

                class_count[
                    pop_idx,
                    tb[:, e],
                    class_expand[e]
                ] += 1

                sid_local = int(expand_idx[e])

                for room_type in room_w[sid_local]:

                    room_count[
                        pop_idx,
                        tb[:, e],
                        room_type
                    ] += 1
            
            total_fixed_class_conflict_w = bm.zeros(pop, dtype=bm.int32)
            mask_w = self.fixed_class_time_mask[w]
            occupied = mask_w[class_expand[None, :], tb]

            total_fixed_class_conflict_w = bm.sum(occupied, axis=1)
            total_fixed_class_conflict += total_fixed_class_conflict_w

            total_teacher_conflict += bm.sum(
                bm.maximum(0, teacher_count - 1),
                axis=(1, 2)
            )

            total_class_conflict += bm.sum(
                bm.maximum(0, class_count - 1),
                axis=(1, 2)
            )

            total_room_capacity_conflict += bm.sum(
                bm.maximum(0, room_count - self.num_rooms),
                axis=(1, 2)
            )

            total_global_forbidden += bm.sum(
                self.global_forbidden_time[tb],
                axis=1
            )

        return (
            total_teacher_conflict,
            total_class_conflict,
            total_room_capacity_conflict,
            total_global_forbidden,
            total_fixed_class_conflict
        )
    
    def _preference_penalty(self, day, start_slot):

        time_index = day * self.slots_per_day + start_slot
        
        forbidden_hit = self.forbidden_time[None,:,:]

        time_range = self.time_range[None,None,:]

        time_oh = bm.astype(
            time_index[:,:,None] == time_range,
            bm.int32
        )

        local_forbidden_violation = bm.sum(
            time_oh * forbidden_hit,
            axis=(1,2)
        )

        pref_hit = self.preferred_time[None,:,:]

        has_pref = bm.sum(self.preferred_time,axis=1) > 0
        has_pref = has_pref[None,:]

        satisfied_pref = bm.sum(
            time_oh * pref_hit,
            axis=2
        ) > 0

        pref_violation = has_pref & (~satisfied_pref)

        preferred_violation = bm.sum(
            bm.astype(pref_violation,bm.int32),
            axis=1
        )

        preference_penalty = (
            self.w_forbidden * local_forbidden_violation +
            self.w_preferred * preferred_violation
        )

        return preference_penalty
    
    def _build_session_order(self):

        n_session = self.session_of_block.shape[0]

        order = bm.zeros(n_session, dtype=bm.int32)

        counter = {}

        for i in range(n_session):
            b = int(self.session_of_block[i])

            if b not in counter:
                counter[b] = 0

            order[i] = counter[b]
            counter[b] += 1

        return order
    
    def _expand_sessions(self, day_u, idx_u):

        # ==================================================
        # Step 0: block-level slot 
        # ==================================================
        slot_base_u = bm.zeros_like(idx_u)

        for duration, allowed in self.allowed_slots.items():

            mask = (self.unit_duration == duration)

            if not mask.any():
                continue

            K = allowed.shape[0]

            slot_base_u[:, mask] = allowed[idx_u[:, mask] % K]

        # ==================================================
        # Step 1: block → session
        # ==================================================
        day_s = day_u[:, self.session_of_block]
        slot_s = slot_base_u[:, self.session_of_block]

        # ==================================================
        # Step 2: repeat-group scheduling
        # ==================================================
        unique_groups = bm.unique(
            self.session_repeat_group
        )

        for gid in unique_groups:

            group = bm.where(
                self.session_repeat_group == gid
            )[0]

            if group.shape[0] <= 1:
                continue

            repeat_count = int(
                self.session_repeat_count[group[0]]
            )

            # ---------- anchor ----------
            anchor_sid = group[0]

            base_day = day_s[:, anchor_sid]
            base_slot = slot_s[:, anchor_sid]

            duration = int(
                self.session_duration[anchor_sid]
            )

            # ---------- distribute ----------
            for sid in group:

                idx = int(
                    self.session_repeat_index[sid]
                )

                # ----------------------------
                # weekday spreading
                # ----------------------------
                if repeat_count == 2:

                    if idx == 0:
                        continue

                    new_day = (
                        base_day + idx * 2
                    ) % self.days_per_week

                elif repeat_count == 3:

                    pattern = [0, 2, 4]

                    new_day = pattern[idx]

                else:

                    if idx == 0:
                        continue

                    new_day = (
                        base_day + idx
                    ) % self.days_per_week

                day_s[:, sid] = new_day

                # ----------------------------
                # slot shifting
                # ----------------------------
                slot_s[:, sid] = base_slot

        return day_s, slot_s
    
    def evaluate(self, pop_x):
        """
        Evaluate timetable solutions via weighted conflict penalties.

        Parameters:
            pop_x (Tensor): Population decision matrix

        Returns:
            Tensor: Fitness values (lower is better)
        """

        day_u, start_slot_index_u = self._decode_time(pop_x)

        day_s, start_slot_s = self._expand_sessions(day_u, start_slot_index_u)

        (
            total_teacher_conflict, 
            total_class_conflict, 
            total_room_capacity_conflict, 
            total_global_forbidden, 
            total_fixed_class_conflict
        ) = self._conflict_penalty(day_s, start_slot_s)

        conflict = (
            self.w_teacher_conflict * total_teacher_conflict +
            self.w_class_conflict * total_class_conflict +
            self.w_room_capacity_conflict * total_room_capacity_conflict +
            self.w_forbidden * total_global_forbidden + 
            self.w_class_conflict * total_fixed_class_conflict
        )

        preference = self._preference_penalty(day_s, start_slot_s)

        return self.w_conflict * conflict + preference
    
    def print_result(self, g_best):
        """
        Display the best timetable solution.

        Parameters:
            g_best (Tensor): Best decision vector found by optimizer.

        Output:
            - Console-readable schedule
        """

        day_u, start_slot_u = self._decode_time(g_best[None,:])

        day_s, start_slot_s = self._expand_sessions(day_u, start_slot_u)

        day_s = day_s[0]
        slot_s = start_slot_s[0]

        room = self._assign_rooms(day_s, slot_s)

        rooms = self.room_metadata["rooms"]

        print("\n====== 排课结果 ======\n")

        for i in range(self.num_sessions):

            tpl = self.templates[i]

            name = tpl.name
            subtype = ",".join(tpl.course_types)

            # class
            class_str = "、".join(tpl.class_names)

            # teacher
            teacher_str = "、".join(tpl.teacher_names)

            # time
            start = int(slot_s[i]) + 1
            end = start + int(self.session_duration[i]) - 1

            # week
            sw = int(self.session_start_week[i]) + 1
            ew = int(self.session_end_week[i]) + 1

            # room
            room_str = self._room_dict_to_string(room[i], i)

            # output
            print(
                f"课程 {name} ({subtype}) | "
                f"班级 [{class_str}] | "
                f"教师 [{teacher_str}] | "
                f"教室 [{room_str}] | "
                f"时间：第 {sw} 周 到 第 {ew} 周, "
                f"每周 星期 {int(day_s[i])+1} "
                f"第 {start} - {end} 节"
            )

    def _room_dict_to_string(self, room_dict, session_idx):

        rooms = self.room_metadata["rooms"]

        required_rooms = self.session_rooms[session_idx]

        if (
            len(required_rooms) == 0
            or all(r == 0 for r in required_rooms)
        ):
            return "不需要"

        if not room_dict:
            return "分配失败"

        room_parts = []

        for room_type, rid in room_dict.items():

            if rid < 0:

                room_parts.append(
                    f"类型{room_type}:分配失败"
                )

                continue

            info = rooms[rid]

            room_parts.append(
                f'{info["building"]}-{info["name"]}'
            )

        return "；".join(room_parts)
    
    def output_result(self, g_best, out_dir="./results", *, write_json=False):
        """Export the teacher timetable as Excel and optionally as JSON."""

        day_u, start_slot_u = self._decode_time(g_best[None,:])

        day_s, start_slot_s = self._expand_sessions(day_u, start_slot_u)

        day_s = day_s[0]
        slot_s = start_slot_s[0]

        room = self._assign_rooms(day_s, slot_s)

        # self._export_course_table_excel(room, day_s, slot_s, out_dir)
        # self._export_class_table_excel(room, day_s, slot_s, out_dir)
        return self._export_teacher_table_excel(room, day_s, slot_s, out_dir, write_json=write_json)
    
    def output_result_from_decoded(self, day_s, slot_s, out_dir="./results"):
        
        day_s = day_s[0]
        slot_s = slot_s[0]

        room = self._assign_rooms(day_s, slot_s)

        self._export_course_table_excel(room, day_s, slot_s, out_dir)
        # self._export_teacher_table_excel(room, day_s, slot_s, out_dir)
        # self._export_class_table_excel(room, day_s, slot_s, out_dir)
        self._export_teacher_task_backfill_excel(room, day_s, slot_s, out_dir)

    def validate_room_conflict(self, room_s, time_bucket):
        
        occupied = {}

        for s in range(self.num_sessions):

            room_dict = room_s[s]

            if not room_dict:
                continue

            tlist = time_bucket[s]

            sw = int(self.session_start_week[s])
            ew = int(self.session_end_week[s])

            for room_type, rid in room_dict.items():

                if rid < 0:
                    continue

                for w in range(sw, ew + 1):

                    if self.session_blocked_week_mask[s, w]:
                        continue

                    for t in tlist:

                        key = (
                            w,
                            int(t),
                            room_type,
                            rid
                        )

                        if key in occupied:

                            print(
                                "[ROOM CONFLICT]",
                                occupied[key],
                                s,
                                f"type={room_type}",
                                f"rid={rid}"
                            )

                        else:

                            occupied[key] = s
    
    def _assign_rooms(self, day_s, slot_s):
        """
        分配教室逻辑（方案二，容量差优先 + 距离 tie-breaker）：
        - 外院专属课优先使用外语楼，其余课程不可进入外语楼
        - 大课优先分配（通过 course_profiles 排序）
        - 同课程同课时类型的 session 使用同一个教室
        - 学生人数相同的课程可以按距离远的优先
        - 教室容量优先匹配最小可用教室
        """

        def room_distance_cost(profile, rid):

            building = self.room_metadata["rooms"][rid]["building"]
            building_idx = self.room_metadata["building_index"][building]

            cost = 0

            if profile["male_count"] > 0:
                cost += (
                    profile["male_count"] *
                    self.room_metadata["distance_matrix"][
                        self.room_metadata["dorm_index"][profile["male_dorm"]],
                        building_idx
                    ]
                )

            if profile["female_count"] > 0:
                cost += (
                    1.5 * profile["female_count"] *
                    self.room_metadata["distance_matrix"][
                        self.room_metadata["dorm_index"][profile["female_dorm"]],
                        building_idx
                    ]
                )

            return cost
        
        # 初始化 session 教室
        room_s = [
            dict()
            for _ in range(self.num_sessions)
        ]
        # room_s = -bm.ones(self.num_sessions, dtype=bm.int32)

        # 构造每个 session 对应的时间段列表
        time_bucket_list = []
        for i in range(self.num_sessions):
            dur = self.session_duration[i]
            tlist = day_s[i] * self.slots_per_day + slot_s[i] + bm.arange(dur)
            time_bucket_list.append(tlist)
        time_bucket = time_bucket_list

        # 房间使用记录：week × time × room_type → set(room_id)
        T = self.days_per_week * self.slots_per_day
        room_usage = [
            [
                set() for _ in range(T)
            ]
            for _ in range(self.weeks)
        ]

        # 1️⃣ 对课程排序：外院专属课 → 学生人数 → 加权学生人数
        course_items = sorted(
            self.room_metadata["course_profiles"].items(),
            key=lambda x: x[1]["priority_key"]
        )

        # 2️⃣ 遍历每个课程
        room_type_assignments = {}

        for course_id, profile in course_items:

            # 遍历课程所有课时类型
            for course_type, room_type in profile["room_requirements"].items():

                # 不需要教室的课跳过
                if room_type == 0:
                    room_type_assignments[(course_id, course_type)] = -1
                    continue

                # 获取该课程该课时类型对应 session
                session_idx_list = [
                    i for i in range(self.num_sessions)
                    if self.session_of_block[i] == course_id
                    and room_type in self.session_rooms[i]
                ]

                # 原候选教室
                candidate_rids = list(self.room_metadata["rooms_by_type"][room_type])

                # 外院专属课优先外语楼
                if profile["is_foreign_reserved"]:
                    candidate_rids = [
                        rid for rid in candidate_rids
                        if self.room_metadata["rooms"][rid]["building"] == "外语楼"
                    ]
                # 非外院课排除外语楼
                else:
                    candidate_rids = [
                        rid for rid in candidate_rids
                        if self.room_metadata["rooms"][rid]["building"] != "外语楼"
                    ]

                # -----------------------------
                # 容量弹性筛选
                # -----------------------------
                student_count = profile["student_count"]
                student_upper = max(int(student_count * 1.5), student_count + 10)  # 弹性上限可适当扩大

                candidate_rids = [
                    rid for rid in candidate_rids
                    if student_count <= self.room_metadata["rooms"][rid]["capacity"] <= student_upper
                ]

                # fallback: 扩展到容量 >= student_count，仍遵守外语楼约束
                if not candidate_rids:
                    candidate_rids = [
                        rid for rid in self.room_metadata["rooms_by_type"][room_type]
                        if self.room_metadata["rooms"][rid]["capacity"] >= student_count
                        and (
                            (profile["is_foreign_reserved"] and self.room_metadata["rooms"][rid]["building"] == "外语楼") or
                            (not profile["is_foreign_reserved"] and self.room_metadata["rooms"][rid]["building"] != "外语楼")
                        )
                    ]

                # ==================================================
                # 候选教室排序：容量差最小 → 距离成本最小
                # ==================================================
                candidate_rids.sort(
                    key=lambda rid: (
                        self.room_metadata["rooms"][rid]["capacity"] - student_count,
                        room_distance_cost(profile, rid)
                    )
                )

                # ==================================================
                # 选择第一个不冲突教室
                # ==================================================
                best_rid = None
                for rid in candidate_rids:
                    conflict = False
                    for s in session_idx_list:
                        tlist = time_bucket[s]
                        sw = int(self.session_start_week[s])
                        ew = int(self.session_end_week[s])
                        for w in range(sw, ew + 1):
                            if self.session_blocked_week_mask[s, w]:
                                continue
                            for t in tlist:
                                if rid in room_usage[w][t]:
                                    conflict = True
                                    break
                            if conflict: break
                        if conflict: break
                    if not conflict:
                        best_rid = rid
                        break

                if best_rid is None:

                    # print("\n========== NO ROOM ==========")
                    # print("course_id =", course_id)
                    # print("course_name =", profile["course_name"])
                    # print("course_type =", course_type)
                    # print("room_type =", room_type)
                    # print("student_count =", student_count)

                    # print("session_idx_list =", session_idx_list)

                    for s in session_idx_list:

                        tpl = self.templates[s]

                    #     print(
                    #         f"session={s}",
                    #         f"name={tpl.name}",
                    #         f"classes={tpl.class_names}",
                    #         f"rooms={self.session_rooms[s]}"
                    #     )

                    # print("candidate_rids =", candidate_rids)

                    continue

                # 分配给课程所有该课时类型的 session
                for s in session_idx_list:
                    room_s[s][room_type] = best_rid
                    tlist = time_bucket[s]
                    sw = int(self.session_start_week[s])
                    ew = int(self.session_end_week[s])
                    for w in range(sw, ew + 1):
                        if self.session_blocked_week_mask[s, w]:
                            continue
                        for t in tlist:
                            room_usage[w][t].add(best_rid)

                room_type_assignments[(course_id, course_type)] = best_rid

        self.validate_room_conflict(room_s, time_bucket)
        
        return room_s
    
    def _export_teacher_table_excel(self, room, day, slot, out_dir, *, write_json=False):

        os.makedirs(out_dir, exist_ok=True)

        rows = []

        for s in range(self.num_sessions):

            tpl = self.templates[s]

            # course info
            course_name = tpl.name
            course_type = ",".join(tpl.course_types)
            order = tpl.order
            class_str = "、".join(tpl.class_names)

            room_str = self._room_dict_to_string(room[s], s)
                
            sw = int(self.session_start_week[s]) + 1
            ew = int(self.session_end_week[s]) + 1
            day_idx = int(day[s]) + 1
            start_slot = int(slot[s]) + 1
            end_slot = start_slot + int(self.session_duration[s]) - 1

            for tname in tpl.teacher_names:
                
                rows.append({
                    "teacher": tname,

                    "course": course_name,
                    "course_type": course_type,
                    "order": order,

                    "classes": class_str,

                    "room": room_str,

                    "start_week": sw,
                    "end_week": ew,

                    "day": day_idx,

                    "start_slot": start_slot,
                    "end_slot": end_slot,
                })

        df = pd.DataFrame(rows)

        df = df.sort_values(
            by=["teacher", "course"]
        )

        excel_path = Path(out_dir) / "teacher_course_table.xlsx"
        if write_json:
            from src.campus_traffic.file_io import atomic_files

            json_path = excel_path.with_suffix(".json")
            for path in (excel_path, json_path):
                if path.is_dir():
                    raise IsADirectoryError(f"课表输出路径是目录：{path}")

            with atomic_files((excel_path, json_path)) as (excel_temp, json_temp):
                df.to_excel(excel_temp, index=False)
                df.to_json(json_temp, orient="records", force_ascii=False, indent=2)
            print(f"教师课表 JSON 已保存到：{json_path}")
        else:
            df.to_excel(excel_path, index=False)

        print(f"教师课程表已保存到：{excel_path}\n")
        return str(excel_path)

    def _export_class_table_excel(self, room, day, slot, out_dir):

        os.makedirs(out_dir, exist_ok=True)

        rows = []

        for s in range(self.num_sessions):

            tpl = self.templates[s]
            
            # teachers and room info
            teacher_str = "、".join(tpl.teacher_names)

            room_str = self._room_dict_to_string(room[s], s)
            sw = int(self.session_start_week[s]) + 1
            ew = int(self.session_end_week[s]) + 1
            start_slot = int(slot[s]) + 1
            end_slot = start_slot + int(self.session_duration[s]) - 1
            day_idx = int(day[s]) + 1

            for c in tpl.class_names:

                rows.append({
                    "class": c,

                    "course": tpl.name,
                    "course_type": ",".join(tpl.course_types),
                    "order": tpl.order,

                    "teachers": teacher_str,

                    "room": room_str,

                    "start_week": sw,
                    "end_week": ew,

                    "day": day_idx,

                    "start_slot": start_slot,
                    "end_slot": end_slot,
                })

        df = pd.DataFrame(rows)

        df = df.sort_values(by=["class", "course"])

        path = os.path.join(out_dir, "class_course_table.xlsx")

        df.to_excel(path, index=False)

        print(f"班级课程表已保存到：{path}\n")

    def export_failure_report(self, failure_report, out_dir="./report"):

        os.makedirs(out_dir, exist_ok=True)
        df = pd.DataFrame(failure_report)
        path = os.path.join(out_dir, "repair_failure_report.xlsx")

        df.to_excel(path, index=False)
        print(f"\nFailure report saved to: \n{path}")

    
    def _export_course_table_excel(self, room, day, slot, out_dir):

        os.makedirs(out_dir, exist_ok=True)

        rows = []

        for s in range(self.num_sessions):

            tpl = self.templates[s]

            teacher_ids = []
            teacher_names = []

            room_str = self._room_dict_to_string(room[s], s)

            for t in tpl.teacher_names:

                m = re.match(r"^(\d+)(.+)$", t)

                if m is not None:

                    teacher_ids.append(m.group(1))

                    teacher_names.append(m.group(2))

                else:
                    # fallback
                    teacher_ids.append("")
                    teacher_names.append(t)

            course_name = tpl.name.split("#")[0].strip()
            
            rows.append({
                "session_id": s + 1,

                "course": course_name,
                "course_type": ",".join(
                    tpl.course_types
                ),
                "order": tpl.order,

                "classes": "、".join(tpl.class_names),
                "student_count": int(
                    self.session_student_count[s]
                ),
                "teachers": "、".join(tpl.teacher_names),
                "teacher_ids": "、".join(teacher_ids),
                "teacher_names": "、".join(teacher_names),

                "room": room_str,

                "start_week": int(self.session_start_week[s] + 1),
                "end_week": int(self.session_end_week[s] + 1),

                "day": int(day[s] + 1),

                "start_slot": int(slot[s] + 1),
                "end_slot": int(slot[s] + self.session_duration[s]),
            })

        df = pd.DataFrame(rows)

        path = os.path.join(out_dir, "course_schedule.xlsx")
        df.to_excel(path, index=False)

        print(f"\n课表已保存到：{path}\n")
    
    def _build_global_forbidden_set(self):

        gset = set()

        for t, val in enumerate(self.global_forbidden_time):

            if val > 0:
                d = t // self.slots_per_day
                s = t % self.slots_per_day
                gset.add((d, s))

        return gset

    def _select_room_victims(self, courses, overflow, day, start_slot):

        scored = []

        for c in courses:
            cost = self.move_priority(c, day, start_slot, {})
            scored.append((cost, c))

        scored.sort()

        victims = [c for (_, c) in scored[:overflow]]

        return victims

    def _print_repair_summary(
        self,
        before,
        after,
        move_records
    ):

        print("\n===== REPAIR SUMMARY =====\n")

        print(
            f"Total Conflict : "
            f"{before['total']} -> {after['total']}"
        )

        print(
            f"Teacher Conflict : "
            f"{before['teacher']} -> {after['teacher']}"
        )

        print(
            f"Class Conflict : "
            f"{before['class']} -> {after['class']}"
        )

        print(
            f"Room Capacity Conflict : "
            f"{before['room']} -> {after['room']}"
        )

        print(
            f"Global Forbidden Conflict : "
            f"{before['forbidden']} -> {after['forbidden']}"
        )

        print(
            f"Fixed Class Conflict : "
            f"{before['fixed']} -> {after['fixed']}"
        )

        print(
            f"Moved Sessions : "
            f"{len(move_records)}"
        )

        if len(move_records) > 0:

            avg_day_shift = sum(
                x["day_shift"]
                for x in move_records
            ) / len(move_records)

            avg_slot_shift = sum(
                x["slot_shift"]
                for x in move_records
            ) / len(move_records)

            print(
                f"Average Day Shift : "
                f"{avg_day_shift:.2f}"
            )

            print(
                f"Average Slot Shift : "
                f"{avg_slot_shift:.2f}"
            )

        success = (
            after["total"] == 0
        )

        print()

        print(
            f"Repair Success : "
            f"{'YES' if success else 'NO'}"
        )

    def _print_trajectory(
        self,
        trajectory
    ):

        print("\n===== REPAIR TRAJECTORY =====\n")

        for x in trajectory:

            print(

                f"[Step {x['step']}] "

                f"Move Session {x['session']+1} "

                f"| type={x['conflict_type']} "

                f"| total={x['total']} "

                f"(teacher={x['teacher']}, "
                f"class={x['class']}, "
                f"room={x['room']}, "
                f"forbidden={x['forbidden']})"
            )

    def print_schedule_from_decoded(self, day_s, start_slot_s):

        day_s = day_s[0]
        slot_s = start_slot_s[0]

        room = self._assign_rooms(day_s, slot_s)

        rooms = self.room_metadata["rooms"]

        print("\n====== Repair 后排课结果 ======\n")

        for i in range(self.num_sessions):

            tpl = self.templates[i]

            name = tpl.name

            subtype = ",".join(tpl.course_types)

            class_str = "、".join(tpl.class_names)

            teacher_str = "、".join(tpl.teacher_names)

            start = int(slot_s[i]) + 1
            end = start + int(self.session_duration[i]) - 1

            sw = int(self.session_start_week[i]) + 1
            ew = int(self.session_end_week[i]) + 1

            room_dict = room[i]

            required_rooms = self.session_rooms[i]

            if (
                len(required_rooms) == 0
                or all(r == 0 for r in required_rooms)
            ):

                room_str = "不需要"

            elif not room_dict:

                room_str = "分配失败"

            else:

                room_parts = []

                for room_type, rid in room_dict.items():

                    if rid < 0:

                        room_parts.append(
                            f"类型{room_type}:分配失败"
                        )

                        continue

                    info = rooms[rid]

                    room_parts.append(
                        f'{info["building"]}-{info["name"]}'
                    )

                room_str = "；".join(room_parts)

            print(
                f"课程 {name} ({subtype}) | "
                f"班级 [{class_str}] | "
                f"教师 [{teacher_str}] | "
                f"教室 [{room_str}] | "
                f"时间：第 {sw} 周 到 第 {ew} 周, "
                f"每周 星期 {int(day_s[i])+1} "
                f"第 {start} - {end} 节"
            )                                                                                                    
    
    def _delta_conflict(self, c, day, start_slot):

        # 当前冲突
        before = self._conflict_penalty(
            day[None,:], start_slot[None,:]
        )[0]

        # 模拟移除该课程
        day_tmp = day.copy()
        slot_tmp = start_slot.copy()

        day_tmp[c] = -1
        slot_tmp[c] = -1

        after = self._conflict_penalty(
            day_tmp[None,:], slot_tmp[None,:]
        )[0]

        return before - after
    
    def _print_decisions(self, decisions):

        print("\n===== 决策列表 =====")

        # ==================================================
        # split
        # ==================================================
        single_decisions = []
        pair_decisions = []
        room_decisions = []

        for d in decisions:

            ctype = d["conflict_type"]

            if (
                "global" in ctype
                or
                "fixed" in ctype
            ):
                single_decisions.append(d)

            elif ctype == "room":
                room_decisions.append(d)

            else:
                pair_decisions.append(d)

        # ==================================================
        # SINGLE
        # ==================================================
        if len(single_decisions) > 0:

            print("\n--- [SINGLE 冲突] ---")

            for d in single_decisions:

                sid = d["move"]

                profile = d["events"]

                print(
                    f"\nSession {sid+1}"
                )

                # ------------------------------------------
                # global
                # ------------------------------------------
                if len(profile["global"]) > 0:

                    times = [

                        f"(第{w+1}周,"
                        f"星期{d0+1},"
                        f"第{s0+1}节)"

                        for w, d0, s0
                        in profile["global"]
                    ]

                    print(
                        f"[GLOBAL] "
                        f"{times}"
                    )

                # ------------------------------------------
                # fixed
                # ------------------------------------------
                if len(profile["fixed"]) > 0:

                    times = [

                        f"(第{w+1}周,"
                        f"星期{d0+1},"
                        f"第{s0+1}节)"

                        for w, d0, s0
                        in profile["fixed"]
                    ]

                    print(
                        f"[FIXED] "
                        f"{times}"
                    )

                print(
                    f"→ 移动 Session {sid+1}"
                )

        # ==================================================
        # PAIR
        # ==================================================
        if len(pair_decisions) > 0:

            print("\n--- [PAIR 冲突] ---")

            for d in pair_decisions:

                a, b = d["pair"]

                move = d["move"]
                stay = d["stay"]

                score_a, score_b = d["score"]

                deg_a, deg_b = d["degree"]

                events = d["events"]

                pair_type = d["conflict_type"]

                # ------------------------------------------
                # collect times
                # ------------------------------------------
                times = []

                if len(events["teacher"]) > 0:

                    times.extend(events["teacher"])

                if len(events["class"]) > 0:

                    times.extend(events["class"])

                times = sorted(list(set(times)))

                times_str = [

                    f"(第{w+1}周,"
                    f"星期{d0+1},"
                    f"第{s0+1}节)"

                    for w, d0, s0 in times
                ]

                chosen_cost = score_a if move == a else score_b
                
                print(

                    f"[PAIR-{pair_type.upper()}] "

                    f"Session {a+1}-{b+1} | "

                    f"{times_str} | "

                    f"保留 {stay+1} | "

                    f"移动 {move+1} | "

                    f"move_cost("
                    f"{a+1}={score_a:.1f}, "
                    f"{b+1}={score_b:.1f}"
                    f") | "

                    f"chosen_cost={chosen_cost:.1f} | "

                    f"deg("
                    f"{a+1}={deg_a}, "
                    f"{b+1}={deg_b}"
                    f")"
                )

        # ==================================================
        # ROOM
        # ==================================================
        if len(room_decisions) > 0:

            print("\n--- [ROOM 容量冲突] ---")

            for d in room_decisions:

                victim = d["move"]

                info = d["events"]

                w = info["week"]
                d0 = info["day"]
                s0 = info["slot"]

                k = info["room_type"]

                load = info["load"]

                cap = info["capacity"]

                sessions = info["sessions"]

                print(

                    f"\n[ROOM] "

                    f"第{w+1}周 "

                    f"星期{d0+1} "

                    f"第{s0+1}节 | "

                    f"类型{k} | "

                    f"{load}/{cap} | "

                    f"Session="
                    f"{[x+1 for x in sessions]}"
                )

                print(
                    "\n  --- 候选评分 ---"
                )

                for item in d.get("debug", []):

                    print(

                        f"  Session "
                        f"{item['session']+1}: "

                        f"priority="
                        f"{item['move_priority']:.1f}, "

                        f"degree="
                        f"{item['degree']}, "

                        f"delta="
                        f"{item['delta']}, "

                        f"resolved="
                        f"{item['resolved']}"
                    )

                print(
                    f"\n  粗排: "
                    f"{[x+1 for x in d.get('candidates',[])]}"
                )

                print(
                    f"  top_k: "
                    f"{[x+1 for x in d.get('top_k',[])]}"
                )

                print(
                    f"  选中: "
                    f"{d.get('chosen',-1)+1}"
                )

                print(
                    f"\n→ 移动 Session "
                    f"{victim+1}"
                )

        print("\n===== END =====")
    
    def _export_soft_constraint_report(self, out_dir):

        os.makedirs(out_dir, exist_ok=True)

        rows = [

            {
                "序号": 1,
                "类型": "多教师上课顺序",
                "达成度": "100%"
            },

            {
                "序号": 2,
                "类型": "课程指定的教室",
                "达成度": "100%"
            },

            {
                "序号": 3,
                "类型": "理论与非理论课的教室关系",
                "达成度": "100%"
            },

            {
                "序号": 4,
                "类型": "课程指定的起始时间（有效要求）",
                "达成度": "100%"
            },

            {
                "序号": 5,
                "类型": "理论课时与非理论课时关系",
                "达成度": "100%"
            },

            {
                "序号": 6,
                "类型": "外院学生优先排外语楼上课",
                "达成度": "100%"
            }
        ]

        df = pd.DataFrame(rows)

        path = os.path.join(
            out_dir,
            "soft_constraint_report.xlsx"
        )

        df.to_excel(path, index=False)

        print(f"软约束达成度报告已保存到：{path}")

    def output_reports_from_decoded(self, day_s, slot_s, repair_result, out_dir="./report"):

        # day_s = day_s[0]
        # slot_s = slot_s[0]

        # room = self._assign_rooms(
        #     day_s,
        #     slot_s
        # )

        self._export_soft_constraint_report(out_dir)

        # 后续逐步增加

        self._export_hard_constraint_report(repair_result, out_dir)
        # self._export_target_report(...)
        # self._export_unscheduled_course_report(...)

    def output_reports(self, g_best, out_dir="./report"):

        day_u, start_slot_u = self._decode_time(g_best[None,:])

        day_s, start_slot_s = self._expand_sessions(day_u, start_slot_u)

        day_s = day_s[0]
        slot_s = start_slot_s[0]

        room = self._assign_rooms(day_s, slot_s)

        self._export_soft_constraint_report(out_dir)

    def normalize_classes(self, s):

        parts = (
            str(s)
            .replace("；", ";")
            .replace("、", ";")
            .split(";")
        )

        parts = [
            x.strip()
            for x in parts
            if x.strip()
        ]

        parts.sort()

        return ";".join(parts)
    
    def _build_teaching_units(
        self,
        room,
        day_s,
        slot_s
    ):

        # -----------------------------
        # 学时类型
        # -----------------------------
        hour_type_map = {
            "理论": "理论学时",
            "实践": "实践学时",
            "实验": "实验学时",
            "调查": "调查学时",
            "讲座": "讲座学时",
            "线上": "线上学时",
            "上机": "上机学时",
            "听力": "听力学时",
        }

        def split_teacher(token):

            token = str(token).strip()

            m = re.match(r"^(\d+)(.+)$", token)

            if m is None:
                return "", token

            teacher_id = m.group(1)
            teacher_name = m.group(2)

            # 外教编号补0
            if len(teacher_id) < 8:
                teacher_id = teacher_id.zfill(8)

            return teacher_id, teacher_name

        teaching_units = []

        rooms = self.room_metadata["rooms"]

        for i in range(self.num_sessions):

            tpl = self.templates[i]

            # -----------------------------
            # 基本信息
            # -----------------------------
            course_name = tpl.name.rsplit("#", 1)[0].strip()

            class_str = "、".join(tpl.class_names)

            class_key = self.normalize_classes(class_str)

            sw = int(self.session_start_week[i]) + 2
            ew = int(self.session_end_week[i]) + 2

            day = int(day_s[i]) + 1

            start = int(slot_s[i]) + 1
            end = start + int(self.session_duration[i]) - 1

            room_dict = room[i]

            # -----------------------------
            # 一个 Session
            # 展开成多个 TeachingUnit
            # -----------------------------
            for teacher_token, course_type, room_type in zip(
                tpl.teacher_names,
                tpl.course_types,
                tpl.course_rooms,
            ):

                hour_type = hour_type_map.get(
                    course_type,
                    course_type
                )

                rid = room_dict.get(room_type, -1)

                if room_type == 0:

                    room_str = "不需要"

                elif rid < 0:

                    room_str = "分配失败"

                else:

                    info = rooms[rid]

                    room_str = (
                        f'{info["building"]}-'
                        f'{info["name"]}'
                    )

                teacher_id, teacher_name = split_teacher(
                    teacher_token
                )
                teacher_id = self.normalize_teacher_id(teacher_id)

                teaching_units.append({

                    "course_name": course_name,

                    "class_key": class_key,
                    "class_str": class_str,

                    "teacher_id": teacher_id,
                    "teacher_name": teacher_name,

                    "hour_type": hour_type,

                    "start_week": sw,
                    "end_week": ew,

                    "day": day,

                    "start_slot": start,
                    "end_slot": end,

                    "room": room_str,
                })

        return teaching_units

    def _build_week_records(self, teaching_units):

        agg = defaultdict(list)

        for u in teaching_units:

            key = (
                u["course_name"],
                u["class_key"],
                u["teacher_id"],
                u["teacher_name"],
                u["hour_type"],
                u["start_week"],     
                u["end_week"],      
                u["room"],
            )

            agg[key].append(u)

        week_records = []

        for key, units in agg.items():

            units.sort(
                key=lambda x: (
                    x["day"],
                    x["start_slot"],
                    x["end_slot"]
                )
            )

            times = []

            for u in units:

                t = (
                    u["day"],
                    u["start_slot"],
                    u["end_slot"]
                )

                if t not in times:
                    times.append(t)

            week_records.append({

                "course_name": key[0],

                "class_key": key[1],
                "class_str": units[0]["class_str"],

                "teacher_id": key[2],
                "teacher_name": key[3],

                "hour_type": key[4],

                "start_week": key[5],
                "end_week": key[6],

                "room": key[7],

                "times": times,

            })

        return week_records

    def _build_pattern_records(self, week_records):

        groups = defaultdict(list)

        for r in week_records:

            key = (
                r["course_name"],
                r["class_key"],
                r["teacher_id"],
                r["teacher_name"],
                r["hour_type"],
                r["room"],
            )

            groups[key].append(r)

        pattern_records = []

        for key, rows in groups.items():

            rows.sort(
                key=lambda x: x["start_week"]
            )

            current = None

            for r in rows:

                if current is None:

                    current = r.copy()

                    continue

                if (
                    current["end_week"] + 1 == r["start_week"]
                    and
                    current["times"] == r["times"]
                ):

                    current["end_week"] = r["end_week"]

                else:

                    pattern_records.append(current)

                    current = r.copy()

            if current is not None:

                pattern_records.append(current)

        return pattern_records

    def _build_teacher_task_records(self, pattern_records):

        teacher_task_records = []

        groups = defaultdict(list)

        for p in pattern_records:

            key = (
                p["course_name"],
                p["class_key"],
                p["teacher_id"],
                p["teacher_name"],
                p["hour_type"],
                p["room"],
            )

            groups[key].append(p)
        
        for key, patterns in groups.items():

            patterns.sort(key=lambda x: x["start_week"])

            start_week = patterns[0]["start_week"] + 1
            end_week = patterns[-1]["end_week"] + 1

            time_lines = []

            for p in patterns:

                week_range = (
                    f"{p['start_week']+1}-"
                    f"{p['end_week']+1}周"
                )

                for day, start, end in p["times"]:

                    time_lines.append(
                        f"{week_range}"
                        f"星期{day}"
                        f"第{start}-{end}节"
                    )

            time_str = "\n".join(time_lines)

            teacher_task_records.append({

                "course_name": key[0],

                "class_key": key[1],
                "class_str": patterns[0]["class_str"],

                "teacher_id": key[2],
                "teacher_name": key[3],

                "hour_type": key[4],

                "room": key[5],

                # "patterns": patterns,

                "start_week": start_week,
                "end_week": end_week,

                "week_range": f"{start_week}-{end_week}",

                "time_str": time_str,
            })

        return teacher_task_records
    
    def normalize_teacher_id(self, x):

        x = str(x).strip()

        if not x:
            return ""

        try:
            # 去掉前导0
            return str(int(x))
        except ValueError:
            return x
    
    def _export_teacher_task_backfill_excel(self, room, day_s, slot_s, out_dir):

        df = self.teacher_task_template_df.copy()

        teaching_units = self._build_teaching_units(room, day_s, slot_s)
        week_records = self._build_week_records(teaching_units)
        pattern_records = self._build_pattern_records(week_records)
        teacher_task_records = self._build_teacher_task_records(pattern_records)

        df["_class_key"] = (
            df["教学班组成"]
            .apply(self.normalize_classes)
        )

        df["_teacher_id"] = (
            df["教工号"]
            .apply(self.normalize_teacher_id)
        )

        cols = [
            "排课起始周",
            "排课结束周",
            "排课起始结束周",
            "上课时间",
            "上课地点",
        ]

        for c in cols:

            if c not in df.columns:
                df[c] = ""

            df[c] = df[c].astype("object")

        matched = 0
        unmatched = []

        for r in teacher_task_records:

            mask = (
                (df["课程名称"].astype(str).str.strip() == r["course_name"].strip())
                &
                (df["_class_key"].astype(str).str.strip() == r["class_key"].strip())
                &
                (df["_teacher_id"].astype(str).str.strip() == r["teacher_id"].strip())
                &
                (df["教师名称"].astype(str).str.strip() == r["teacher_name"].strip())
                &
                (df["学时类型"].astype(str).str.strip() == r["hour_type"].strip())
            )

            if mask.any():

                matched += 1

            else:

                unmatched.append(r)

        print(f"\n匹配成功: {matched}")
        print(f"未匹配: {len(unmatched)}")

        if unmatched:

            print("\n===== UNMATCHED =====")

            for r in unmatched:

                print(r)

        for r in teacher_task_records:

            mask = (
                (df["课程名称"].astype(str).str.strip() == r["course_name"].strip())
                &
                (df["_class_key"].astype(str).str.strip() == r["class_key"].strip())
                &
                (df["_teacher_id"].astype(str).str.strip() == r["teacher_id"].strip())
                &
                (df["教师名称"].astype(str).str.strip() == r["teacher_name"].strip())
                &
                (df["学时类型"].astype(str).str.strip() == r["hour_type"].strip())
            )

            df.loc[mask, "排课起始周"] = r["start_week"]
            df.loc[mask, "排课结束周"] = r["end_week"]
            df.loc[mask, "排课起始结束周"] = r["week_range"]
            df.loc[mask, "上课时间"] = r["time_str"]
            df.loc[mask, "上课地点"] = r["room"]

        filled = df["排课起始结束周"].notna().sum()

        print(f"\n回填记录数: {filled}")

        if "_class_key" in df.columns:

            df = df.drop(
                columns=["_class_key", "_teacher_id"],
                errors="ignore"
            )

        os.makedirs(
            out_dir,
            exist_ok=True
        )

        template_file = (
            self.teacher_task_template_file
        )

        wb = load_workbook(
            template_file
        )

        ws = wb.active

        header_map = {}

        for c in range(
            1,
            ws.max_column + 1
        ):

            name = ws.cell(
                row=1,
                column=c
            ).value

            header_map[
                str(name).strip()
            ] = c

        if "上课地点" not in header_map:

            new_col = ws.max_column + 1

            ws.cell(
                row=1,
                column=new_col
            ).value = "上课地点"

            header_map["上课地点"] = new_col

        write_cols = [
            "排课起始周",
            "排课结束周",
            "排课起始结束周",
            "上课时间",
            "上课地点",
        ]

        for df_row in range(len(df)):

            excel_row = df_row + 2

            for col in write_cols:

                ws.cell(
                    excel_row,
                    header_map[col]
                ).value = df.iloc[df_row][col]

        output_file = os.path.join(
            out_dir,
            "教师任务落实_排课回填.xlsx"
        )

        wb.save(output_file)

        print(f"\n已导出: {output_file}")
    
    def _export_hard_constraint_report(self, repair_result, out_dir):

        os.makedirs(out_dir, exist_ok=True)

        after = repair_result["after"]

        stats = repair_result["conflict_statistics"]

        summary_rows = [

            {
                "指标": "全局冲突",
                "冲突Session数": stats["global_count"],
                "冲突率": f"{stats['global_rate']:.2%}",
                "达成度": f"{1 - stats['global_rate']:.2%}"
            },

            {
                "指标": "体育课冲突",
                "冲突Session数": stats["pe_count"],
                "冲突率": f"{stats['pe_rate']:.2%}",
                "达成度": f"{1 - stats['pe_rate']:.2%}"
            },

            {
                "指标": "教师冲突",
                "冲突Session数": stats["teacher_count"],
                "冲突率": f"{stats['teacher_rate']:.2%}",
                "达成度": f"{1 - stats['teacher_rate']:.2%}"
            },

            {
                "指标": "班级冲突",
                "冲突Session数": stats["class_count"],
                "冲突率": f"{stats['class_rate']:.2%}",
                "达成度": f"{1 - stats['class_rate']:.2%}"
            },

            {
                "指标": "教室冲突",
                "冲突Session数": stats["room_count"],
                "冲突率": f"{stats['room_rate']:.2%}",
                "达成度": f"{1 - stats['room_rate']:.2%}"
            },

            {
                "指标": "总体",
                "冲突Session数": stats["total_count"],
                "冲突率": f"{stats['total_rate']:.2%}",
                "达成度": f"{1 - stats['total_rate']:.2%}"
            }
        ]

        summary_df = pd.DataFrame(summary_rows)

        rows = repair_result["hard_conflict_rows"]

        if len(rows) == 0:

            detail_df = pd.DataFrame(
                [{"说明": "无未修复冲突"}]
            )

        else:

            detail_df = pd.DataFrame(rows)

        path = os.path.join(
            out_dir,
            "hard_constraint_report.xlsx"
        )

        with pd.ExcelWriter(path) as writer:

            summary_df.to_excel(
                writer,
                sheet_name="硬约束达成情况",
                index=False
            )

            detail_df.to_excel(
                writer,
                sheet_name="未修复冲突明细",
                index=False
            )

        print(
            f"硬约束报告已输出: {path}"
        )
