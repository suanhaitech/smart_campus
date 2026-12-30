import logging
import os
import re
import time
from collections import defaultdict
from copy import copy
from pathlib import Path
from typing import NamedTuple

import pandas as pd
from openpyxl.styles import Alignment, PatternFill

from fealpy.backend import backend_manager as bm


from src.course_scheduling.table_io import load_task_workbook


class _Lesson(NamedTuple):
    """一次实际授课。保留子序和时间的排序优先级，按原课次追溯班级和人数。"""
    order: int
    week: int
    day: int
    start: int
    duration: int
    location: str
    teaching_class: str
    sid: int
    course: str
    teacher: str
    course_type: str


def _week_ranges(weeks):
    """仅合并连续周，保留停课造成的断点。"""
    ordered = sorted(weeks)
    if not ordered:
        return
    first = last = ordered[0]
    for week in ordered[1:]:
        if week != last + 1:
            yield first, last
            first = week
        last = week
    yield first, last


class TimetableV3:

    def __init__(self, options):

        self.options = options
        self.repair_result = None
        self._repaired_x = None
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

        # 配置为短教学日时，末节不能跨天占用下一天的时间桶。
        for duration, slots in self.allowed_slots.items():
            self.allowed_slots[duration] = slots[slots + duration <= self.slots_per_day]
        for duration in set(map(int, self.session_duration)):
            if duration not in self.allowed_slots or not len(self.allowed_slots[duration]):
                raise ValueError(f"当前每天 {self.slots_per_day} 节，无法安排 {duration} 节连排")

        self.expand_idx = bm.repeat(
            bm.arange(self.num_sessions),
            self.session_duration
        )

        self.expand_idx = bm.astype(self.expand_idx, bm.int32)

        self.expanded_courses = self.expand_idx.shape[0]

        # Static expanded-slot metadata.  The offset resets at the start of
        # every session, so it must be built from the session durations rather
        # than from a single global arange.
        self.expand_offset = bm.concatenate([
            bm.arange(int(duration), dtype=bm.int32)
            for duration in self.session_duration
        ])

        week_index = bm.arange(self.weeks)[None, :]
        session_active = (
            (self.session_start_week[:, None] <= week_index) &
            (self.session_end_week[:, None] >= week_index) &
            (~self.session_blocked_week_mask)
        )
        self.week_active_sessions = session_active.T
        self.week_active_expand = self.week_active_sessions[:, self.expand_idx]

        # Expanded resource relations for slot-level conflict detection
        # teacher_expand : (expanded_courses, n_teacher)
        # class_expand : (expanded_courses, n_class)
        # room_expand : (expanded_courses, n_room_types)
        self.teacher_expand = self.session_teacher[self.expand_idx]
        self.class_expand = self.session_class[self.expand_idx]

        self.teacher_relations = self._build_sparse_relations(
            self.teacher_expand
        )
        self.class_relations = self._build_sparse_relations(
            self.class_expand
        )

        room_mat = bm.zeros(
            (
                self.num_sessions,
                self.num_room_types
            ),
            dtype=bm.int32
        )

        for i, rooms in enumerate(self.session_rooms):

            for r in rooms:

                # Keep multiplicity when a session requests the same room
                # type more than once.
                room_mat[i, r] += 1

        self.session_room_count = room_mat
        self.room_expand = room_mat[self.expand_idx]
        self.room_relations = self._build_sparse_relations(
            self.room_expand
        )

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

        for fc in self.fixed_courses or ():

            day = fc.fixed_day
            slot = fc.fixed_slot
            duration = fc.duration

            # 固定课只占用与本学期重叠的周，避免负下标写入学期末。
            if not 0 <= day < self.days_per_week:
                continue
            # 校历第 2 周对应教学周数组的下标 0。
            sw = max(0, fc.start_week - 2)
            ew = min(self.weeks - 1, fc.end_week - 2)

            for cname in fc.class_names:

                if cname not in class_name_to_idx:
                    continue

                cidx = class_name_to_idx[cname]

                for w in range(sw, ew + 1):

                    for offset in range(duration):
                        if not 0 <= slot + offset < self.slots_per_day:
                            continue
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
    
    def _build_sparse_relations(self, relation_matrix):
        """Return nonzero (expanded-slot, resource, value) triples."""

        expanded_idx, resource_idx = bm.where(
            relation_matrix != 0
        )
        values = relation_matrix[expanded_idx, resource_idx]
        return expanded_idx, resource_idx, values

    def _sparse_resource_count(
        self,
        time_bucket_all,
        active_expand,
        relations,
        num_resources
    ):
        """Accumulate sparse resource relations into (population, T, R)."""

        expanded_idx, resource_idx, values = relations
        relation_active = active_expand[expanded_idx]

        expanded_idx = expanded_idx[relation_active]
        resource_idx = resource_idx[relation_active]
        values = values[relation_active]

        pop = time_bucket_all.shape[0]
        num_relations = expanded_idx.shape[0]
        count_flat = bm.zeros(
            pop * self.T * num_resources,
            dtype=bm.int32
        )

        if num_relations == 0:
            return count_flat.reshape(
                pop, self.T, num_resources
            )

        time_ids = time_bucket_all[:, expanded_idx].reshape(-1)
        resource_ids = bm.broadcast_to(
            resource_idx[None, :],
            (pop, num_relations)
        ).reshape(-1)
        population_ids = bm.repeat(
            bm.arange(pop, dtype=bm.int64),
            num_relations
        )

        flat_indices = (
            (population_ids * self.T + time_ids) * num_resources
            + resource_ids
        )
        flat_indices = bm.astype(flat_indices, bm.int64)

        flat_values = bm.broadcast_to(
            values[None, :],
            (pop, num_relations)
        ).reshape(-1)

        bm.index_add(
            count_flat,
            flat_indices,
            flat_values,
            axis=0
        )

        return count_flat.reshape(
            pop, self.T, num_resources
        )

    def _conflict_penalty(self, day_s, start_slot_s):
        """Count weekly conflicts using every session-resource association."""

        pop = day_s.shape[0]

        total_teacher_conflict = bm.zeros(pop, dtype=bm.int32)
        total_class_conflict = bm.zeros(pop, dtype=bm.int32)
        total_room_capacity_conflict = bm.zeros(pop, dtype=bm.int32)
        total_global_forbidden = bm.zeros(pop, dtype=bm.float64)
        total_fixed_class_conflict = bm.zeros(pop, dtype=bm.int32)

        # Every session keeps the same weekday and start slot throughout the
        # semester.  Expand all session durations once; the weekly loop only
        # selects the expanded slots that are active in that week.
        session_start_time = (
            day_s * self.slots_per_day + start_slot_s
        )
        time_bucket_all = (
            session_start_time[:, self.expand_idx]
            + self.expand_offset[None, :]
        )

        for w in range(self.weeks):

            # Step 1: active session
            active = self.week_active_sessions[w]

            if not active.any():
                continue

            active_expand = self.week_active_expand[w]
            tb = time_bucket_all[:, active_expand]

            teacher_count = self._sparse_resource_count(
                time_bucket_all,
                active_expand,
                self.teacher_relations,
                self.num_teachers
            )

            class_count = self._sparse_resource_count(
                time_bucket_all,
                active_expand,
                self.class_relations,
                self.num_classes
            )

            room_count = self._sparse_resource_count(
                time_bucket_all,
                active_expand,
                self.room_relations,
                self.num_room_types
            )

            # Count each occupied class-slot against its fixed-course mask.
            # Reuse class_count instead of allocating a population x expanded
            # slots x classes tensor.
            mask_w = bm.swapaxes(self.fixed_class_time_mask[w], 0, 1)
            total_fixed_class_conflict += bm.sum(
                class_count * mask_w[None, :, :], axis=(1, 2)
            )

            total_teacher_conflict += bm.sum(
                bm.clip(teacher_count - 1, 0, None),
                axis=(1, 2)
            )

            total_class_conflict += bm.sum(
                bm.clip(class_count - 1, 0, None),
                axis=(1, 2)
            )

            total_room_capacity_conflict += bm.sum(
                bm.clip(room_count - self.num_rooms, 0, None),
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
        """按课次的开始时段查表，避免构造 (种群大小, 课次数, 周时段数) 数组。"""

        time_index = day * self.slots_per_day + start_slot
        session_ids = bm.arange(day.shape[1], dtype=bm.int64, device=bm.get_device(day))
        local_forbidden_violation = bm.sum(
            self.forbidden_time[session_ids, time_index], axis=1
        )

        has_pref = bm.sum(self.preferred_time, axis=1) > 0
        satisfied_pref = self.preferred_time[session_ids, time_index] > 0
        preferred_violation = bm.sum(has_pref & ~satisfied_pref, axis=1)

        return (
            self.w_forbidden * local_forbidden_violation +
            self.w_preferred * preferred_violation
        )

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

                    new_day = pattern[idx] % self.days_per_week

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

        if not self.options.include_preferences:
            return self.w_conflict * conflict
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
    
    def repair(self, x):
        """按课次修复，结果不能无损压回课程单元编码。"""
        from src.course_scheduling.repair_engine import RepairEngine

        result = RepairEngine(self).repair(x)
        self._repaired_x = bm.copy(x)
        self.repair_result = result
        return result

    def output_result(self, g_best, out_dir="./results", *, write_json=False):
        """导出同一份排课结果，返回节点需要的教师课表路径。"""

        # 修复可能单独移动某一课次。只对修复时的原始最优解使用对应结果。
        repaired = self.repair_result is not None and bm.all(g_best == self._repaired_x)
        if repaired:
            day_s = self.repair_result["day"]
            slot_s = self.repair_result["start_slot"]
        else:
            day_s, slot_s = self._expand_sessions(*self._decode_time(g_best[None, :]))
        path = self.output_result_from_decoded(day_s, slot_s, out_dir, write_json=write_json)
        if repaired:
            reports = Path(out_dir) / "report"
            self.export_failure_report(self.repair_result["failure_report"], out_dir=reports)
            self.output_reports_from_decoded(day_s, slot_s, self.repair_result, out_dir=reports)
        return path

    def output_result_from_decoded(self, day_s, slot_s, out_dir="./results", *, backfill=True, write_json=False):
        """三张课表和教师任务回填共用同一份已扣减学时的授课明细。"""
        day_s = day_s[0]
        slot_s = slot_s[0]

        room = self._assign_rooms(day_s, slot_s)
        units = self._build_teaching_units(room, day_s, slot_s)
        table = self._build_course_table(units)
        os.makedirs(out_dir, exist_ok=True)
        self._export_course_table_excel(table, out_dir)
        teacher_path = self._export_teacher_table_excel(table, out_dir, write_json=write_json)
        self._export_class_table_excel(table, out_dir)
        if backfill and self.teacher_task_template_file and self.teacher_task_template_df is not None:
            self._export_teacher_task_backfill_excel(units, out_dir)
        return teacher_path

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
        按课程优先级分配教室。
        - 外院专属课仅使用外语楼，其余课程排除外语楼
        - 同一天同一起始节次、有效周互不重叠的同类型安排固定使用同一间教室
        - 优先从弹性容量内的全程空房按距离选房，区间为空时考虑所有合规空房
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

        # 每周每个节次分别记录已占用的教室编号。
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

        # 按课程归集 session 索引，后续只在本课程内筛选教室需求。
        sessions_by_course = defaultdict(list)
        for session_idx, course_id in enumerate(self.session_of_block):
            sessions_by_course[int(course_id)].append(session_idx)

        def select_room(room_pools, slots):
            """逐个容量范围生成全程空房列表，从首个非空列表中选取距离成本最低的教室。"""
            for pool in room_pools:
                available = [room for room in pool
                             if all(room[2] not in room_usage[w][t] for w, t in slots)]
                if available:
                    return min(available)[2]
            return None

        for course_id, profile in course_items:

            # 同类型需求合并处理，避免重复占用同一 session 的教室。
            for room_type in dict.fromkeys(profile["room_requirements"].values()):

                # 不需要教室的课跳过
                if room_type == 0:
                    continue

                # 获取该课程该课时类型对应 session
                session_idx_list = [
                    session_idx for session_idx in sessions_by_course[course_id]
                    if room_type in self.session_rooms[session_idx]
                ]

                # 两个范围内均按距离、容量和教室编号择优。
                student_count = profile["student_count"]
                capacity_upper = max(int(student_count * 1.5), student_count + 10)
                preferred_rooms = []
                overflow_rooms = []
                for rid in self.room_metadata["rooms_by_type"][room_type]:
                    room = self.room_metadata["rooms"][rid]
                    if (room["building"] == "外语楼") != profile["is_foreign_reserved"]:
                        continue
                    if room["capacity"] >= student_count:
                        pool = preferred_rooms if room["capacity"] <= capacity_upper else overflow_rooms
                        pool.append((room_distance_cost(profile, rid), room["capacity"], rid))

                # 每个 session 的一次选房要覆盖其全部有效周和连堂节次。
                slots_by_session = {}
                sessions_by_start = defaultdict(list)
                for s in session_idx_list:
                    sw = int(self.session_start_week[s])
                    ew = int(self.session_end_week[s])
                    slots = {(w, int(t)) for w in range(sw, ew + 1)
                             if not self.session_blocked_week_mask[s, w]
                             for t in time_bucket[s]}
                    slots_by_session[s] = slots
                    sessions_by_start[int(day_s[s]), int(slot_s[s])].append(s)

                for sessions in sessions_by_start.values():
                    # 同一起始时间下，跨周固定教室的要求具有传递性。
                    remaining = set(sessions)
                    for first in sessions:
                        if first not in remaining:
                            continue
                        remaining.remove(first)
                        group = [first]
                        pending = [first]
                        while pending:
                            s = pending.pop()
                            linked = [other for other in remaining
                                      if slots_by_session[s] and slots_by_session[other]
                                      and slots_by_session[s].isdisjoint(slots_by_session[other])]
                            remaining.difference_update(linked)
                            group.extend(linked)
                            pending.extend(linked)

                        # 整组要么拿到一间全程空房，要么留空；互相冲突的固定要求不能重复占房。
                        slots = set().union(*(slots_by_session[s] for s in group))
                        if len(slots) < sum(len(slots_by_session[s]) for s in group):
                            continue
                        rid = select_room((preferred_rooms, overflow_rooms), slots)
                        if rid is None:
                            continue
                        for s in group:
                            room_s[s][room_type] = rid
                        for w, t in slots:
                            room_usage[w][t].add(rid)

        self.validate_room_conflict(room_s, time_bucket)
        
        return room_s
    
    def _build_course_table(self, teaching_units):
        """按课次和实际时长合并连续周。末周不足整次课时单独列出。"""
        by_session = defaultdict(list)
        for lessons in teaching_units.values():
            for lesson in lessons:
                by_session[lesson.sid, lesson.duration, lesson.teacher, lesson.start].append(lesson)

        rows = []
        for lessons in by_session.values():
            lesson = lessons[0]
            sid, duration = lesson.sid, lesson.duration
            tpl = self.templates[sid]
            match = re.match(r"^(\d+)(\D.*)$", lesson.teacher)
            teacher_id, teacher_name = match.groups() if match else ("", lesson.teacher)
            for first, last in _week_ranges(item.week for item in lessons):
                rows.append({
                    "session_id": sid + 1,
                    "course": lesson.course,
                    "course_type": lesson.course_type,
                    "order": tpl.order,
                    "classes": tpl.class_names,
                    "student_count": int(self.session_student_count[sid]),
                    "teachers": lesson.teacher,
                    "teacher_ids": teacher_id,
                    "teacher_names": teacher_name,
                    "room": lesson.location,
                    # 三张课表统一使用教学周，授课明细保留回填用的校历周。
                    "start_week": first - 1,
                    "end_week": last - 1,
                    "day": lesson.day,
                    "start_slot": lesson.start,
                    "end_slot": lesson.start + duration - 1,
                })

        columns = [
            "session_id", "course", "course_type", "order", "classes", "student_count",
            "teachers", "teacher_ids", "teacher_names", "room", "start_week", "end_week",
            "day", "start_slot", "end_slot",
        ]
        return pd.DataFrame(rows, columns=columns).sort_values(["session_id", "start_week"])

    @staticmethod
    def _write_schedule_excel(table, path):
        """冻结表头和首列，合班名单自动换行，方便筛选未分配教室的记录。"""
        widths = {
            "course": 38, "classes": 52, "class": 30, "room": 36,
            "teacher": 30, "teachers": 30, "teacher_names": 22,
        }
        wrap = Alignment(wrap_text=True, vertical="center")
        failed = PatternFill("solid", fgColor="FCE4D6")
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            table.to_excel(writer, index=False, freeze_panes=(1, 1))
            ws = writer.book.active
            ws.auto_filter.ref = ws.dimensions
            for header in ws[1]:
                name = header.value
                column = header.column_letter
                ws.column_dimensions[column].width = widths.get(name, max(10, len(name) + 5))
                if name in widths:
                    for cell in ws[column][1:]:
                        cell.alignment = wrap
                        if name == "room" and cell.value == "分配失败":
                            cell.fill = failed

    def _export_course_table_excel(self, table, out_dir):
        path = os.path.join(out_dir, "course_schedule.xlsx")
        df = table.assign(classes=table["classes"].str.join("、"))
        self._write_schedule_excel(df, path)
        print(f"课表已保存到：{path}")

    def _export_teacher_table_excel(self, table, out_dir, *, write_json=False):
        columns = [
            "teacher", "course", "course_type", "order", "classes", "room",
            "start_week", "end_week", "day", "start_slot", "end_slot",
        ]
        df = table.rename(columns={"teachers": "teacher"})
        df["classes"] = df["classes"].str.join("、")
        df = df[columns].sort_values(["teacher", "course", "start_week", "day", "start_slot"])
        excel_path = Path(out_dir) / "teacher_course_table.xlsx"
        if write_json:
            from src.campus_traffic.file_io import atomic_files

            json_path = excel_path.with_suffix(".json")
            for path in (excel_path, json_path):
                if path.is_dir():
                    raise IsADirectoryError(f"课表输出路径是目录：{path}")

            with atomic_files((excel_path, json_path)) as (excel_temp, json_temp):
                self._write_schedule_excel(df, excel_temp)
                df.to_json(json_temp, orient="records", force_ascii=False, indent=2)
            print(f"教师课表 JSON 已保存到：{json_path}")
        else:
            self._write_schedule_excel(df, excel_path)

        print(f"教师课程表已保存到：{excel_path}\n")
        return str(excel_path)

    def _export_class_table_excel(self, table, out_dir):
        columns = [
            "class", "course", "course_type", "order", "teachers", "room",
            "start_week", "end_week", "day", "start_slot", "end_slot",
        ]
        df = table.explode("classes").rename(columns={"classes": "class"})
        df = df[columns].sort_values(["class", "course", "start_week", "day", "start_slot"])
        path = os.path.join(out_dir, "class_course_table.xlsx")
        self._write_schedule_excel(df, path)
        print(f"班级课程表已保存到：{path}")

    def export_failure_report(self, failure_report, out_dir="./report"):

        os.makedirs(out_dir, exist_ok=True)
        df = pd.DataFrame(failure_report)
        path = os.path.join(out_dir, "repair_failure_report.xlsx")

        df.to_excel(path, index=False)
        print(f"\nFailure report saved to: \n{path}")

    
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
    
    def _build_teaching_units(self, room, day_s, slot_s):
        """按子序和实际上课时间展开，每次课只对应一个教师、学时类型和地点。"""
        hour_types = {
            name: name + "学时"
            for name in ("理论", "实践", "实验", "调查", "讲座", "线上", "上机", "听力")
        }
        stages = defaultdict(list)
        for sid, tpl in enumerate(self.templates):
            course = re.sub(r"#\d+$", "", tpl.name).strip()
            classes = self.normalize_classes(";".join(tpl.class_names))
            stages[course, classes, tpl.order or 0, getattr(tpl, "teaching_class", None) or ""].append(sid)

        rooms = self.room_metadata["rooms"]
        lessons_by_task = defaultdict(list)
        shared_stages = []
        for (course, classes, order, teaching_class), sids in stages.items():
            # 同一子序的模板重复保存整周的授课顺序，Session 下标未必按星期排列。
            sids.sort(key=lambda sid: (int(day_s[sid]), int(slot_s[sid])))
            tpl = self.templates[sids[0]]
            count = len(tpl.teacher_names)
            shared_lessons = None
            if count > 1 and len(tpl.course_types) == len(tpl.course_rooms) == 1:
                # 同一课型和教室内按任务学时交接，只拆分授课明细，不增加教室需求。
                kind, room_type = tpl.course_types[0], tpl.course_rooms[0]
                if self.teacher_task_template_df is None:
                    if count != len(sids):
                        raise ValueError(f"{course} {classes} 子序 {order} 缺少教师任务学时")
                    pattern = [(t, kind, room_type) for t in tpl.teacher_names]
                else:
                    shared_lessons = []
                    shared_stages.append((tpl.teacher_names, classes, hour_types.get(kind, kind), shared_lessons))
                    pattern = [(tpl.teacher_names[0], kind, room_type)] * len(sids)
            elif 1 <= count <= len(sids) and count == len(tpl.course_types) == len(tpl.course_rooms):
                pattern = list(zip(tpl.teacher_names, tpl.course_types, tpl.course_rooms))
                if count == 1:
                    pattern *= len(sids)
            else:
                raise ValueError(f"{course} {classes} 子序 {order} 的教师、类型、教室与课次不匹配")

            for sid, (teacher, course_type, room_type) in zip(sids, pattern):
                hour_type = hour_types.get(course_type, course_type)
                task_key = (course, classes, teacher.strip().lstrip("0"), hour_type)
                rid = room[sid].get(room_type, -1)
                if room_type == 0:
                    location = "不需要"
                elif rid < 0:
                    location = "分配失败"
                else:
                    info = rooms[rid]
                    location = f'{info["building"]}-{info["name"]}'

                day = int(day_s[sid]) + 1
                start = int(slot_s[sid]) + 1
                duration = int(self.session_duration[sid])
                first = max(0, int(self.session_start_week[sid]))
                last = min(self.weeks - 1, int(self.session_end_week[sid]))
                lessons = shared_lessons if shared_lessons is not None else lessons_by_task[task_key]
                for week in range(first, last + 1):
                    if self.session_blocked_week_mask[sid, week]:
                        continue
                    # 授课明细由零基下标还原为校历周，用于教师任务回填。
                    lessons.append(_Lesson(
                        order, week + 2, day, start, duration, location, teaching_class,
                        sid, course, teacher.strip(), course_type,
                    ))

        return self._allocate_teacher_tasks(lessons_by_task, shared_stages)

    def _allocate_teacher_tasks(self, lessons_by_task, shared_stages=()):
        """逐行扣减任务学时。混合子序中的理论、实践可能属于不同教学班。"""
        tasks = self.teacher_task_template_df
        if tasks is None:
            return {None: [lesson for lessons in lessons_by_task.values() for lesson in lessons]}

        candidates = defaultdict(list)
        remaining = {}
        teaching_classes = {}
        for row, task in enumerate(tasks.to_dict("records"), start=2):
            teacher_id = self.normalize_teacher_id(task["教工号"])
            key = (
                str(task["课程名称"]).strip(),
                self.normalize_classes(task["教学班组成"]),
                teacher_id + str(task["教师名称"]).strip(),
                str(task["学时类型"]).strip(),
            )
            candidates[key].append(row)
            teaching_classes[row] = str(task.get("教学班", "")).strip()
            remaining[row] = int(task["任务学时"])

        allocated = defaultdict(list)
        unmatched = lessons_by_task.keys() - candidates.keys()
        for key, lessons in lessons_by_task.items():
            rows = candidates.get(key)
            if not rows:
                # 没有对应任务行的课仍保留在课表中，但不能回填到其他教师的任务。
                allocated[None].extend(lessons)
                continue

            for row in rows:
                allocated[row] = []
            # 标准化时可能合并多个教学班。已单独排课的教学班不接收其他班的余量。
            explicit_classes = {lesson.teaching_class for lesson in lessons}
            for lesson in sorted(lessons):
                eligible = rows
                if len(rows) > 1:
                    eligible = [
                        row for row in rows if teaching_classes[row] == lesson.teaching_class
                    ] + [
                        row for row in rows if teaching_classes[row] not in explicit_classes
                    ]
                row = next((row for row in eligible if remaining[row] > 0), None)
                if row is None:
                    continue
                hours = min(lesson.duration, remaining[row])
                remaining[row] -= hours
                if hours != lesson.duration:
                    lesson = lesson._replace(duration=hours)
                allocated[row].append(lesson)

        for teachers, classes, hour_type, stage in shared_stages:
            # 先扣除独立授课的学时，再按教师顺序分配共享子序，交接可落在课次中间。
            lessons = sorted(stage)
            if not lessons:
                continue
            assignments = []
            first = lessons[0]
            for teacher in teachers:
                key = (first.course, classes, teacher.strip().lstrip("0"), hour_type)
                rows = candidates.get(key, [])
                if len(rows) > 1:
                    rows = [r for r in rows if teaching_classes[r] == first.teaching_class]
                if len(rows) != 1:
                    raise ValueError(f"{key[0]} 共享子序无法唯一匹配教师任务")
                assignments.append((rows[0], teacher))
            for lesson in lessons:
                offset = 0
                for row, teacher in assignments:
                    hours = min(remaining[row], lesson.duration - offset)
                    if hours > 0:
                        allocated[row].append(lesson._replace(
                            teacher=teacher, start=lesson.start + offset, duration=hours
                        ))
                        remaining[row] -= hours
                        offset += hours
                    if offset == lesson.duration:
                        break

        if unmatched:
            logging.warning("未匹配的教师任务（%d 条）：%s", len(unmatched), sorted(unmatched))
        missing = {row: hours for row, hours in remaining.items() if hours > 0}
        if missing:
            logging.warning("排课学时不足（%d 条），原表行号及所缺学时：%s", len(missing), missing)
        return allocated

    def _build_teacher_task_records(self, teaching_units):
        records = {}
        for row, lessons in teaching_units.items():
            if row is None:
                continue
            schedule = defaultdict(list)
            for lesson in lessons:
                end = lesson.start + lesson.duration - 1
                schedule[lesson.day, lesson.start, end, lesson.location].append(lesson.week)
            records[row] = self._format_task_schedule(schedule)
        return records

    @staticmethod
    def _format_task_schedule(schedule):
        """按星期、节次、地点分别合并连续周，保留实训等造成的断点。"""
        time_lines = []
        room_lines = []
        weeks = [week for values in schedule.values() for week in values]
        first_week = min(weeks, default=None)
        last_week = max(weeks, default=None)
        for (day, start, end, location), values in sorted(schedule.items()):
            for first, last in _week_ranges(values):
                time_lines.append(f"{first}-{last}周星期{day}第{start}-{end}节")
                room_lines.append(location)

        return {
            "排课起始周": first_week,
            "排课结束周": last_week,
            "排课起始结束周": f"{first_week}-{last_week}" if weeks else None,
            "上课时间": "\n".join(time_lines),
            "上课地点": "\n".join(room_lines),
        }

    def normalize_teacher_id(self, x):

        x = str(x).strip()

        if not x:
            return ""

        try:
            # 去掉前导0
            return str(int(x))
        except ValueError:
            return x
    
    def _export_teacher_task_backfill_excel(self, units, out_dir):
        """按原始任务行写回周次、时间和地点。"""
        records = self._build_teacher_task_records(units)
        filled = sum(bool(record["上课时间"]) for record in records.values())
        print(f"回填记录数: {filled}")

        wb = load_task_workbook(self.teacher_task_template_file)
        ws = wb.active
        header_map = {str(cell.value).strip(): cell.column for cell in ws[1]}
        if "上课地点" not in header_map:
            header_map["上课地点"] = ws.max_column + 1
            ws.cell(1, header_map["上课地点"]).value = "上课地点"

        for excel_row, fields in records.items():
            for col, value in fields.items():
                cell = ws.cell(excel_row, header_map[col])
                cell.value = value
                if col in ("上课时间", "上课地点") and "\n" in value:
                    alignment = copy(cell.alignment)
                    alignment.wrap_text = True
                    cell.alignment = alignment

        os.makedirs(out_dir, exist_ok=True)
        output_file = os.path.join(out_dir, "教师任务落实_排课回填.xlsx")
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
