from fealpy.backend import backend_manager as bm
from collections import defaultdict, deque
import logging


class _NoFeasibleALNSCandidate(Exception):
    """Signal that a destroyed group cannot be placed in this round."""


class RepairEngine:
    """用自适应大邻域搜索调整冲突簇，再逐课次处理剩余冲突。

    按课程、每周上课次数或单个课次解锁时段。没有可行候选时回滚本轮，
    最终保留原始解和修复后的冲突统计，供导出及核对使用。
    """

    def __init__(self, timetable):
        self.tt = timetable
        self.w_teacher = 100
        self.w_class = 100
        self.w_room = 50
        self.w_teacher_forbidden = 20
        self.w_global_forbidden = 100000
        self.w_fixed_class = 100000
        self.destroy_rates = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8]
        self.destroy_operators = [
            {
                "id": "O1",
                "name": "Cluster Destroy",
                "weight": 5.0,
                "score": 0.0,
                "times": 0,
                "total_score": 0.0,
                "total_times": 0,
                "operator": self._destroy_cluster,
            },
            {
                "id": "O2",
                "name": "Course Destroy",
                "weight": 5.0,
                "score": 0.0,
                "times": 0,
                "total_score": 0.0,
                "total_times": 0,
                "operator": self._destroy_course,
            },
            {
                "id": "O3",
                "name": "Occurrence Destroy",
                "weight": 5.0,
                "score": 0.0,
                "times": 0,
                "total_score": 0.0,
                "total_times": 0,
                "operator": self._destroy_occurrence,
            },
            {
                "id": "O4",
                "name": "Session Destroy",
                "weight": 5.0,
                "score": 0.0,
                "times": 0,
                "total_score": 0.0,
                "total_times": 0,
                "operator": self._destroy_session,
            },
        ]
        self.logger = logging.getLogger(__name__)

    def _log(self, message=""):
        self.logger.info(message)

    def repair(self, x):
        # 保留优化器输出的逐项计数，供修复前后对照。
        day_u, start_slot_u = self.tt._decode_time(x[None, :])
        day_s, start_slot_s = self.tt._expand_sessions(day_u, start_slot_u)
        (
            before_teacher_conflict,
            before_class_conflict,
            before_room_capacity_conflict,
            before_global_forbidden,
            before_fixed_class_conflict,
        ) = self.tt._conflict_penalty(day_s, start_slot_s)
        before_total_conflict = (
            before_teacher_conflict
            + before_class_conflict
            + before_room_capacity_conflict
            + before_global_forbidden
            + before_fixed_class_conflict
        )
        self.logger.info("\n===== BEFORE =====")
        self._log(f"教师冲突: {before_teacher_conflict}")
        self._log(f"班级冲突: {before_class_conflict}")
        self._log(f"教室冲突: {before_room_capacity_conflict}")
        self._log(f"禁排冲突: {before_global_forbidden}")
        self._log(f"固定课程冲突: {before_fixed_class_conflict}")
        self._log(f"总冲突: {before_total_conflict}")
        day_s = day_s[0]
        start_slot_s = start_slot_s[0]
        current_day_s = bm.copy(day_s)
        current_start_slot_s = bm.copy(start_slot_s)
        current_total_conflict = before_total_conflict.item()
        best_day_s = bm.copy(current_day_s)
        best_start_slot_s = bm.copy(current_start_slot_s)
        best_total_conflict = current_total_conflict
        best_history = [best_total_conflict]

        # 先保留修复前的冲突明细，再按冲突图的连通分量生成候选。
        conflict_before = self._detect_session_conflicts(day_s, start_slot_s)
        cluster_state = self._analysis(conflict_before)
        max_round = len(cluster_state)
        segment_length = 12
        for r in range(max_round):
            if not cluster_state:
                break
            self._log(f"\n========== Repair Round {r+1} ==========")

            # Step 13: Select Destroy Operator
            operator = self._select_operator()
            self._log(f"{operator['id']} | {operator['name']}")

            # Step 14: Destroy
            repair_target = operator["operator"](operator, cluster_state)

            # Step 15：Build Repair State
            repair_state = self._build_repair_state(
                repair_target, current_day_s, current_start_slot_s
            )

            # Step 16: Repair
            operator["times"] += 1
            operator["total_times"] += 1
            try:
                repair_result = self._repair(repair_state)
            except _NoFeasibleALNSCandidate as error:
                self._log(f"ALNS round {r + 1} rolled back. {error}")
                if (r + 1) % segment_length == 0:
                    self._update_operator_weights()
                best_history.append(best_total_conflict)
                continue
            candidate_day_s = repair_result["day_s"]
            candidate_start_slot_s = repair_result["start_slot_s"]

            # Step 17: Evaluate
            (
                after_teacher_conflict,
                after_class_conflict,
                after_room_capacity_conflict,
                after_global_forbidden,
                after_fixed_class_conflict,
            ) = self.tt._conflict_penalty(candidate_day_s[None, :], candidate_start_slot_s[None, :])
            after_total_conflict = (
                after_teacher_conflict
                + after_class_conflict
                + after_room_capacity_conflict
                + after_global_forbidden
                + after_fixed_class_conflict
            ).item()
            gain = current_total_conflict - after_total_conflict
            operator["score"] += gain
            operator["total_score"] += gain

            # Step 18: Acceptance
            accept_worse_probability = 0.2
            if gain < 0:
                if bm.random.rand(1).item() < accept_worse_probability:
                    self._log("Accept worse candidate.")
                    current_day_s = candidate_day_s
                    current_start_slot_s = candidate_start_slot_s
                    current_total_conflict = after_total_conflict
                else:
                    self._log("Reject candidate.")
            else:
                self._log("Accept candidate.")
                current_day_s = candidate_day_s
                current_start_slot_s = candidate_start_slot_s
                current_total_conflict = after_total_conflict

            # Update Best Solution
            if current_total_conflict < best_total_conflict:
                best_day_s = bm.copy(current_day_s)
                best_start_slot_s = bm.copy(current_start_slot_s)
                best_total_conflict = current_total_conflict
                self._log("New best solution.")
            self._log(
                f"""
            Cluster: {repair_target["cluster"]["cluster_id"]}
            Current: {current_total_conflict}
            Candidate: {after_total_conflict}
            Gain: {gain}
            Best: {best_total_conflict}
            """
            )
            if (r + 1) % segment_length == 0:

                # Step 19: Update Operator Weight
                self._update_operator_weights()
            best_history.append(best_total_conflict)
            if best_total_conflict == 0 or r + 1 == max_round:
                break
            cluster_state = self._analysis(
                self._detect_session_conflicts(current_day_s, current_start_slot_s)
            )
        self._log("\n===== OPERATOR STATISTICS =====")
        for operator in self.destroy_operators:
            total_times = operator["total_times"]
            total_score = operator["total_score"]
            if total_times > 0:
                average_gain = total_score / total_times
            else:
                average_gain = 0.0
            self._log(
                f"{operator['id']} | "
                f"{operator['name']} | "
                f"Times: {total_times} | "
                f"Total Gain: {total_score:.2f} | "
                f"Average Gain: {average_gain:.2f} | "
                f"Weight: {operator['weight']:.4f}"
            )
        day_s = bm.copy(best_day_s)
        start_slot_s = bm.copy(best_start_slot_s)
        conflict = self._detect_session_conflicts(day_s, start_slot_s)
        conflict_sessions = self._get_conflict_sessions(conflict)
        degree = self._compute_session_degree(conflict)
        room_usage = self._build_room_usage(day_s, start_slot_s)
        decisions = self._decide_moves(
            conflict, day_s, start_slot_s, degree, conflict_sessions, room_usage
        )
        move_list = self._build_move_list(decisions, degree, day_s, start_slot_s)
        day_s, start_slot_s, conflict_after, failure_report, hard_conflict_rows = self._apply_moves(
            move_list, day_s, start_slot_s, room_usage
        )
        day_s = day_s[None, :]
        start_slot_s = start_slot_s[None, :]
        (
            after_teacher_conflict,
            after_class_conflict,
            after_room_capacity_conflict,
            after_global_forbidden,
            after_fixed_class_conflict,
        ) = self.tt._conflict_penalty(day_s, start_slot_s)
        after_total_conflict = (
            after_teacher_conflict
            + after_class_conflict
            + after_room_capacity_conflict
            + after_global_forbidden
            + after_fixed_class_conflict
        )
        self._log("\n===== AFTER REPAIR =====")
        self._log(f"教师冲突: {after_teacher_conflict}")
        self._log(f"班级冲突: {after_class_conflict}")
        self._log(f"教室冲突: {after_room_capacity_conflict}")
        self._log(f"禁排冲突: {after_global_forbidden}")
        self._log(f"固定课程冲突: {after_fixed_class_conflict}")
        self._log(f"总冲突: {after_total_conflict}")
        conflict_statistics = self._compute_conflict_statistics(conflict_after)
        repair_result = {
            "day": day_s,
            "start_slot": start_slot_s,
            "before": {
                "teacher": before_teacher_conflict,
                "class": before_class_conflict,
                "room": before_room_capacity_conflict,
                "global": before_global_forbidden,
                "fixed": before_fixed_class_conflict,
                "total": before_total_conflict,
            },
            "after": {
                "teacher": after_teacher_conflict,
                "class": after_class_conflict,
                "room": after_room_capacity_conflict,
                "global": after_global_forbidden,
                "fixed": after_fixed_class_conflict,
                "total": after_total_conflict,
            },
            "conflict_before": conflict_before,
            "best_history": best_history,
            "conflict_after": conflict_after,
            "decisions": decisions,
            "move_list": move_list,
            "degree": degree,
            "room_usage": room_usage,
            "failure_report": failure_report,
            "hard_conflict_rows": hard_conflict_rows,
            "conflict_statistics": conflict_statistics,
        }
        return repair_result

    def _build_candidate(self, course, day_s, start_slot_s):
        days = []
        start_slots = []
        for occurrence in course["occurrence_state"]:
            sid = occurrence["sessions"][0]
            days.append(int(day_s[sid]))
            start_slots.append(int(start_slot_s[sid]))
        return {"day": days, "start_slot": start_slots}

    def _count_cluster_conflicts(self, cluster_courses, day_s, start_slot_s, repair_state):
        teacher_conflict = 0
        class_conflict = 0
        room_capacity_conflict = 0
        global_forbidden = 0
        fixed_class_conflict = 0
        for course in cluster_courses:
            candidate = self._build_candidate(course, day_s, start_slot_s)
            candidate = self._evaluate_course_candidate(candidate, course, repair_state)
            teacher_conflict += candidate["teacher_conflict"]
            class_conflict += candidate["class_conflict"]
            room_capacity_conflict += candidate["room_conflict"]
            global_forbidden += candidate["global_forbidden_conflict"]
            fixed_class_conflict += candidate["fixed_class_conflict"]
        return (
            teacher_conflict,
            class_conflict,
            room_capacity_conflict,
            global_forbidden,
            fixed_class_conflict,
        )

    def _update_operator_weights(self, reaction_factor=0.5, min_weight=5):
        self._log("\n===== UPDATE OPERATOR WEIGHTS =====")
        for operator in self.destroy_operators:
            if operator["times"] == 0:
                continue
            average_score = operator["score"] / operator["times"]
            old_weight = operator["weight"]
            new_weight = (1 - reaction_factor) * operator[
                "weight"
            ] + reaction_factor * average_score
            operator["weight"] = max(min_weight, new_weight)
            self._log(
                f"{operator['id']} | "
                f"Times: {operator['times']} | "
                f"Score: {operator['score']} | "
                f"Average: {average_score:.2f} | "
                f"Weight: "
                f"{old_weight:.4f} -> "
                f"{operator['weight']:.4f}"
            )
            operator["score"] = 0.0
            operator["times"] = 0

    def _release_cluster(self, repair_state):
        repair_target = repair_state["repair_target"]
        courses = repair_target["courses"]
        for course in courses:
            repair_state = self._release_course(course, repair_state)
        return repair_state

    def _release_courses(self, repair_state):
        courses = repair_state["repair_target"]["courses"]
        for course in courses:
            repair_state = self._release_course(course, repair_state)
        return repair_state

    def _release_course(self, course, repair_state):
        for occurrence in course["occurrence_state"]:
            repair_state = self._release_occurrence(occurrence, repair_state)
        return repair_state

    def _release_occurrences(self, repair_state):
        occurrences = repair_state["repair_target"]["occurrences"]
        for occurrence in occurrences:
            repair_state = self._release_occurrence(occurrence, repair_state)
        return repair_state

    def _release_occurrence(self, occurrence, repair_state):
        for session in occurrence["session_state"]:
            repair_state = self._release_session(session, repair_state)
        return repair_state

    def _release_sessions(self, repair_state):
        sessions = repair_state["repair_target"]["sessions"]
        for session in sessions:
            repair_state = self._release_session(session, repair_state)
        return repair_state

    def _release_session(self, session, repair_state):
        repair_state = self._release_room_usage(session, repair_state)
        repair_state = self._release_teacher_schedule(session, repair_state)
        repair_state = self._release_class_schedule(session, repair_state)
        sid = session["session_id"]
        repair_state["day_s"][sid] = -1
        repair_state["start_slot_s"][sid] = -1
        return repair_state

    def _release_teacher_schedule(self, session, repair_state):
        sid = session["session_id"]
        day_s = repair_state["day_s"]
        start_slot_s = repair_state["start_slot_s"]
        teacher_schedule = repair_state["teacher_schedule"]
        teachers = bm.where(self.tt.session_teacher[sid])[0]
        d = int(day_s[sid])
        slot0 = int(start_slot_s[sid])
        dur = int(self.tt.session_duration[sid])
        sw = int(self.tt.session_start_week[sid])
        ew = int(self.tt.session_end_week[sid])
        for w in range(sw, ew + 1):
            if self.tt.session_blocked_week_mask[sid, w]:
                continue
            for offset in range(dur):
                slot = slot0 + offset
                if slot >= self.tt.slots_per_day:
                    raise ValueError(f"Invalid slot expansion: " f"session={sid}, " f"slot={slot}")
                t = d * self.tt.slots_per_day + slot
                for teacher in teachers:
                    key = (int(teacher), w, t)
                    teacher_schedule[key].discard(sid)
                    if len(teacher_schedule[key]) == 0:
                        del teacher_schedule[key]
        return repair_state

    def _release_class_schedule(self, session, repair_state):
        sid = session["session_id"]
        day_s = repair_state["day_s"]
        start_slot_s = repair_state["start_slot_s"]
        class_schedule = repair_state["class_schedule"]
        classes = bm.where(self.tt.session_class[sid])[0]
        d = int(day_s[sid])
        slot0 = int(start_slot_s[sid])
        dur = int(self.tt.session_duration[sid])
        sw = int(self.tt.session_start_week[sid])
        ew = int(self.tt.session_end_week[sid])
        for w in range(sw, ew + 1):
            if self.tt.session_blocked_week_mask[sid, w]:
                continue
            for offset in range(dur):
                slot = slot0 + offset
                if slot >= self.tt.slots_per_day:
                    raise ValueError(f"Invalid slot expansion: " f"session={sid}, " f"slot={slot}")
                t = d * self.tt.slots_per_day + slot
                for cls in classes:
                    key = (int(cls), w, t)
                    class_schedule[key].discard(sid)
                    if len(class_schedule[key]) == 0:
                        del class_schedule[key]
        return repair_state

    def _release_room_usage(self, session, repair_state):
        sid = session["session_id"]
        day_s = repair_state["day_s"]
        start_slot_s = repair_state["start_slot_s"]
        room_usage = repair_state["room_usage"]
        room_types = self.tt.session_rooms[sid]
        d = int(day_s[sid])
        slot0 = int(start_slot_s[sid])
        dur = int(self.tt.session_duration[sid])
        sw = int(self.tt.session_start_week[sid])
        ew = int(self.tt.session_end_week[sid])
        for w in range(sw, ew + 1):
            if self.tt.session_blocked_week_mask[sid, w]:
                continue
            for offset in range(dur):
                slot = slot0 + offset
                if slot >= self.tt.slots_per_day:
                    raise ValueError(f"Invalid slot expansion: " f"session={sid}, " f"slot={slot}")
                t = d * self.tt.slots_per_day + slot
                for room_type in room_types:
                    key = (w, t, room_type)
                    room_usage[key] -= 1
        return repair_state

    def _greedy_course_repair(self, repair_state):
        repair_target = repair_state["repair_target"]
        cluster = repair_target["cluster"]
        repair_state = self._repair_courses(repair_state)
        return repair_state

    def _repair_courses(self, repair_state):
        courses = repair_state["repair_target"]["courses"]
        for course in courses:
            repair_state = self._repair_course(course, repair_state)
        return repair_state

    def _build_course_candidate(self, day, start_slot):
        candidate = {"day": day, "start_slot": start_slot}
        return candidate

    def _generate_course_candidates(self, course, repair_state):
        course_candidates = {"course": course, "candidates": []}
        placements = self._enumerate_course_placements(course, repair_state)
        for placement in placements:
            candidate = self._build_course_candidate(placement["day"], placement["start_slot"])
            course_candidates["candidates"].append(candidate)
        return course_candidates

    def _enumerate_course_placements(self, course, repair_state):
        day_patterns = self._enumerate_course_days(course, repair_state)
        slot_patterns = self._enumerate_course_start_slots(course, repair_state)
        placements = self._combine_course_placements(day_patterns, slot_patterns)
        return placements

    def _enumerate_course_days(self, course, repair_state):
        spw = len(course["course"]["occurrences"])
        if spw == 1:
            return [[day] for day in range(self.tt.days_per_week)]
        if spw == 2:
            return self._enumerate_2spw_days()
        elif spw == 3:
            return self._enumerate_3spw_days()
        else:
            raise _NoFeasibleALNSCandidate(f"Unsupported spw: {spw}")

    def _enumerate_2spw_days(self):
        return [[0, 2], [0, 3], [0, 4], [1, 3], [1, 4], [2, 4]]

    def _enumerate_3spw_days(self):
        return [[0, 2, 4]]

    def _enumerate_course_start_slots(self, course, repair_state):
        spw = len(course["course"]["occurrences"])
        if spw == 1:
            occurrence = next(iter(course["course"]["occurrences"].values()))
            duration = max(int(self.tt.session_duration[sid]) for sid in occurrence["sessions"])
            return [[int(slot)] for slot in self.tt.allowed_slots[duration]]
        if spw == 2:
            return self._enumerate_2spw_start_slots()
        elif spw == 3:
            return self._enumerate_3spw_start_slots()
        else:
            raise _NoFeasibleALNSCandidate(f"Unsupported spw: {spw}")

    def _enumerate_2spw_start_slots(self):
        start_slots = self.tt.allowed_slots[2].tolist()
        patterns = []
        for slot1 in start_slots:
            for slot2 in start_slots:
                patterns.append([slot1, slot2])
        return patterns

    def _enumerate_3spw_start_slots(self):
        start_slots = self.tt.allowed_slots[2].tolist()
        patterns = []
        for slot1 in start_slots:
            for slot2 in start_slots:
                for slot3 in start_slots:
                    patterns.append([slot1, slot2, slot3])
        return patterns

    def _combine_course_placements(self, day_patterns, slot_patterns):
        placements = []
        for day_pattern in day_patterns:
            for slot_pattern in slot_patterns:
                placement = {"day": day_pattern, "start_slot": slot_pattern}
                placements.append(placement)
        return placements

    def _repair_cluster_destroy(self, repair_state):

        # repair_target = repair_state["repair_target"]

        # cluster = repair_target["cluster"]

        # courses = repair_target["courses"]
        repair_state = self._release_cluster(repair_state)
        repair_state = self._greedy_course_repair(repair_state)
        return repair_state

    def _evaluate_teacher_conflict(self, candidate, course, repair_state):
        """
        Evaluate the number of teacher conflicts
        if the course is placed according to the candidate.
        """
        teacher_conflict = 0
        teacher_schedule = repair_state["teacher_schedule"]
        occurrences = course["course"]["occurrences"]
        for occurrence_index, occurrence in occurrences.items():
            day = candidate["day"][occurrence_index]
            start_slot = candidate["start_slot"][occurrence_index]
            sessions = occurrence["sessions"]
            current_sessions = set(sessions)
            base_time_slot = day * self.tt.slots_per_day
            for sid in sessions:
                teacher_ids = bm.nonzero(self.tt.session_teacher[sid])[0]
                duration = int(self.tt.session_duration[sid])
                sw = int(self.tt.session_start_week[sid])
                ew = int(self.tt.session_end_week[sid])
                for teacher in map(int, teacher_ids):
                    for week in range(sw, ew + 1):
                        if self.tt.session_blocked_week_mask[sid, week]:
                            continue
                        for offset in range(duration):
                            time_slot = base_time_slot + start_slot + offset
                            key = (teacher, week, time_slot)
                            occupied_sessions = teacher_schedule.get(key, set())
                            other_sessions = occupied_sessions - current_sessions
                            teacher_conflict += len(other_sessions)
        return teacher_conflict

    def _evaluate_class_conflict(self, candidate, course, repair_state):
        """
        Evaluate the number of class conflicts
        if the course is placed according to the candidate.
        """
        class_conflict = 0
        class_schedule = repair_state["class_schedule"]
        occurrences = course["course"]["occurrences"]
        for occurrence_index, occurrence in occurrences.items():
            day = candidate["day"][occurrence_index]
            start_slot = candidate["start_slot"][occurrence_index]
            sessions = occurrence["sessions"]
            current_sessions = set(sessions)
            for sid in sessions:
                class_ids = bm.nonzero(self.tt.session_class[sid])[0]
                duration = int(self.tt.session_duration[sid])
                sw = int(self.tt.session_start_week[sid])
                ew = int(self.tt.session_end_week[sid])
                for class_id in map(int, class_ids):
                    for week in range(sw, ew + 1):
                        if self.tt.session_blocked_week_mask[sid, week]:
                            continue
                        for offset in range(duration):
                            slot = start_slot + offset
                            time_slot = day * self.tt.slots_per_day + slot
                            key = (class_id, week, time_slot)
                            occupied_sessions = class_schedule.get(key, set())
                            other_sessions = occupied_sessions - current_sessions
                            class_conflict += len(other_sessions)
        return class_conflict

    def _evaluate_room_conflict(self, candidate, course, repair_state):
        """
        Evaluate the incremental room capacity conflict
        if the course is placed according to the candidate.
        """
        room_conflict = 0
        room_margin = 0
        room_usage = repair_state["room_usage"]
        occurrences = course["course"]["occurrences"]
        for occurrence_index, occurrence in occurrences.items():
            day = candidate["day"][occurrence_index]
            start_slot = candidate["start_slot"][occurrence_index]
            sessions = occurrence["sessions"]
            for sid in sessions:
                room_types = self.tt.session_rooms[sid]
                duration = int(self.tt.session_duration[sid])
                sw = int(self.tt.session_start_week[sid])
                ew = int(self.tt.session_end_week[sid])
                for week in range(sw, ew + 1):
                    if self.tt.session_blocked_week_mask[sid, week]:
                        continue
                    for offset in range(duration):
                        slot = start_slot + offset
                        time_slot = day * self.tt.slots_per_day + slot
                        for room_type in room_types:
                            key = (week, time_slot, room_type)
                            demand = room_usage.get(key, 0)
                            supply = int(self.tt.num_rooms[room_type])
                            margin = supply - demand
                            room_margin += margin
                            old_overflow = max(0, demand - supply)
                            new_overflow = max(0, demand + 1 - supply)
                            room_conflict += new_overflow - old_overflow
        return room_conflict, room_margin

    def _evaluate_teacher_forbidden(self, candidate, course, repair_state):
        teacher_forbidden_conflict = 0
        occurrences = course["course"]["occurrences"]
        for occurrence_index, occurrence in occurrences.items():
            day = candidate["day"][occurrence_index]
            start_slot = candidate["start_slot"][occurrence_index]
            time_slot = day * self.tt.slots_per_day + start_slot
            sessions = occurrence["sessions"]
            for sid in sessions:
                if self.tt.forbidden_time[sid, time_slot]:
                    teacher_forbidden_conflict += 1
        return teacher_forbidden_conflict

    def _evaluate_global_forbidden(self, candidate, course, repair_state):
        global_forbidden_conflict = 0
        occurrences = course["course"]["occurrences"]
        for occurrence_index, occurrence in occurrences.items():
            day = candidate["day"][occurrence_index]
            start_slot = candidate["start_slot"][occurrence_index]
            for sid in occurrence["sessions"]:
                duration = int(self.tt.session_duration[sid])
                sw = int(self.tt.session_start_week[sid])
                ew = int(self.tt.session_end_week[sid])
                for week in range(sw, ew + 1):
                    if self.tt.session_blocked_week_mask[sid, week]:
                        continue
                    for offset in range(duration):
                        slot = start_slot + offset
                        time_slot = day * self.tt.slots_per_day + slot
                        global_forbidden_conflict += self.tt.global_forbidden_time[time_slot]
        return int(global_forbidden_conflict)

    def _evaluate_fixed_class_conflict(self, candidate, course, repair_state):
        fixed_class_conflict = 0
        occurrences = course["course"]["occurrences"]
        for occurrence_index, occurrence in occurrences.items():
            day = candidate["day"][occurrence_index]
            start_slot = candidate["start_slot"][occurrence_index]
            for sid in occurrence["sessions"]:
                classes = bm.nonzero(self.tt.session_class[sid])[0]
                duration = int(self.tt.session_duration[sid])
                sw = int(self.tt.session_start_week[sid])
                ew = int(self.tt.session_end_week[sid])
                for week in range(sw, ew + 1):
                    if self.tt.session_blocked_week_mask[sid, week]:
                        continue
                    for offset in range(duration):
                        slot = start_slot + offset
                        time_slot = day * self.tt.slots_per_day + slot
                        for cls in classes:
                            fixed_class_conflict += self.tt.fixed_class_time_mask[
                                week, int(cls), time_slot
                            ]
        return int(fixed_class_conflict)

    def _evaluate_candidate_score(
        self,
        teacher_conflict,
        class_conflict,
        room_conflict,
        teacher_forbidden_conflict,
        global_forbidden_conflict,
        fixed_class_conflict,
    ):
        """
        Compute the weighted score of a candidate.
        Lower scores indicate better candidates.
        """
        score = (
            self.w_teacher * teacher_conflict
            + self.w_class * class_conflict
            + self.w_room * room_conflict
            + self.w_teacher_forbidden * teacher_forbidden_conflict
            + self.w_global_forbidden * global_forbidden_conflict
            + self.w_fixed_class * fixed_class_conflict
        )
        return score

    def _evaluate_course_candidate(self, candidate, course, repair_state):
        teacher_conflict = self._evaluate_teacher_conflict(candidate, course, repair_state)
        class_conflict = self._evaluate_class_conflict(candidate, course, repair_state)
        room_conflict, room_margin = self._evaluate_room_conflict(candidate, course, repair_state)
        teacher_forbidden_conflict = self._evaluate_teacher_forbidden(
            candidate, course, repair_state
        )
        global_forbidden_conflict = self._evaluate_global_forbidden(candidate, course, repair_state)
        fixed_class_conflict = self._evaluate_fixed_class_conflict(candidate, course, repair_state)
        score = self._evaluate_candidate_score(
            teacher_conflict,
            class_conflict,
            room_conflict,
            teacher_forbidden_conflict,
            global_forbidden_conflict,
            fixed_class_conflict,
        )
        candidate["teacher_conflict"] = teacher_conflict
        candidate["class_conflict"] = class_conflict
        candidate["room_conflict"] = room_conflict
        candidate["room_margin"] = room_margin
        candidate["teacher_forbidden_conflict"] = teacher_forbidden_conflict
        candidate["global_forbidden_conflict"] = global_forbidden_conflict
        candidate["fixed_class_conflict"] = fixed_class_conflict
        candidate["score"] = score
        return candidate

    def _evaluate_course_candidates(self, course_candidates, repair_state):
        course = course_candidates["course"]
        occurrences = course["course"]["occurrences"]
        course_candidates["candidates"] = [
            self._evaluate_course_candidate(candidate, course, repair_state)
            for candidate in course_candidates["candidates"]
            if all(
                self._is_alns_placement_available(
                    sid, candidate["day"][index], candidate["start_slot"][index]
                )
                for index, occurrence in occurrences.items()
                for sid in occurrence["sessions"]
            )
        ]
        return course_candidates

    def _candidate_sort_key(self, candidate):
        return (candidate["score"], -candidate["room_margin"])

    def _select_best_candidate(self, course_candidates):
        candidates = course_candidates["candidates"]
        if not candidates:
            if "course" in course_candidates:
                occurrences = course_candidates["course"]["course"]["occurrences"].values()
                sessions = [sid for occurrence in occurrences for sid in occurrence["sessions"]]
            elif "occurrences" in course_candidates:
                sessions = [
                    sid
                    for occurrence in course_candidates["occurrences"]
                    for sid in occurrence["sessions"]
                ]
            else:
                sessions = [course_candidates["session"]["session_id"]]
            raise _NoFeasibleALNSCandidate(f"No feasible placement for sessions {sessions}.")
        best_candidate = min(candidates, key=self._candidate_sort_key)
        return best_candidate

    def _apply_course_candidate(self, best_candidate, course, repair_state):
        occurrences = course["occurrence_state"]
        teacher_schedule = repair_state["teacher_schedule"]
        class_schedule = repair_state["class_schedule"]
        room_usage = repair_state["room_usage"]
        for occurrence in occurrences:
            occurrence_index = occurrence["occurrence_index"]
            day = best_candidate["day"][occurrence_index]
            start_slot = best_candidate["start_slot"][occurrence_index]
            sessions = occurrence["sessions"]
            for sid in sessions:
                repair_state["day_s"][sid] = day
                repair_state["start_slot_s"][sid] = start_slot
                teachers = bm.where(self.tt.session_teacher[sid])[0]
                classes = bm.where(self.tt.session_class[sid])[0]
                room_types = self.tt.session_rooms[sid]
                duration = int(self.tt.session_duration[sid])
                sw = int(self.tt.session_start_week[sid])
                ew = int(self.tt.session_end_week[sid])
                for week in range(sw, ew + 1):
                    if self.tt.session_blocked_week_mask[sid, week]:
                        continue
                    for offset in range(duration):
                        slot = start_slot + offset
                        time_slot = day * self.tt.slots_per_day + slot
                        for teacher in teachers:
                            key = (int(teacher), week, time_slot)
                            teacher_schedule[key].add(sid)
                        for cls in classes:
                            key = (int(cls), week, time_slot)
                            class_schedule[key].add(sid)
                        for room_type in room_types:
                            key = (week, time_slot, room_type)
                            room_usage[key] += 1
        return repair_state

    def _repair_course(self, course, repair_state):
        course_candidates = self._generate_course_candidates(course, repair_state)
        course_candidates = self._evaluate_course_candidates(course_candidates, repair_state)
        best_candidate = self._select_best_candidate(course_candidates)
        repair_state = self._apply_course_candidate(
            best_candidate, course_candidates["course"], repair_state
        )
        return repair_state

    def _enumerate_occurrence_days(self, occs, repair_state):
        course = occs[0]["course"]
        destroyed_occurrence_ids = {occ["occurrence_index"] for occ in occs}
        fixed_occurrences = [
            occ
            for occ in course["occurrence_state"]
            if occ["occurrence_index"] not in destroyed_occurrence_ids
        ]
        fixed_occurrence = fixed_occurrences[0]
        sid = fixed_occurrence["sessions"][0]
        fixed_day = repair_state["day_s"][sid]
        candidate_days = []
        for day in range(self.tt.days_per_week):
            if abs(day - fixed_day) >= 2:
                candidate_days.append(day)
        return candidate_days

    def _enumerate_occurrence_start_slots(self, occs, repair_state):
        slots = []
        for start_slot in range(self.tt.slots_per_day):
            if start_slot % 2 == 0:
                slots.append(start_slot)
        return slots

    def _combine_occurrence_placements(self, day_patterns, slot_patterns):
        placements = []
        for day in day_patterns:
            for start_slot in slot_patterns:
                placements.append({"day": day, "start_slot": start_slot})
        return placements

    def _enumerate_occurrence_placements(self, occs, repair_state):
        day_patterns = self._enumerate_occurrence_days(occs, repair_state)
        slot_patterns = self._enumerate_occurrence_start_slots(occs, repair_state)
        placements = self._combine_occurrence_placements(day_patterns, slot_patterns)
        return placements

    def _build_occurrence_candidate(self, day, start_slot):
        candidate = {"day": day, "start_slot": start_slot}
        return candidate

    def _generate_occurrence_candidates(self, occs, repair_state):
        occurrence_candidates = {"occurrences": occs, "candidates": []}
        placements = self._enumerate_occurrence_placements(occs, repair_state)
        for placement in placements:
            candidate = self._build_occurrence_candidate(placement["day"], placement["start_slot"])
            occurrence_candidates["candidates"].append(candidate)
        return occurrence_candidates

    def _group_occurrences_by_course(self, occurrences):
        course_groups = defaultdict(list)
        for occurrence in occurrences:
            course_id = occurrence["course"]["course_id"]
            course_groups[course_id].append(occurrence)
        return course_groups

    def _evaluate_occurrence_candidates(self, occurrence_candidates, repair_state):
        occurrences = occurrence_candidates["occurrences"]
        occurrence_candidates["candidates"] = [
            self._evaluate_occurrence_candidate(candidate, occurrences[0], repair_state)
            for candidate in occurrence_candidates["candidates"]
            if all(
                self._is_alns_placement_available(sid, candidate["day"], candidate["start_slot"])
                for occurrence in occurrences
                for sid in occurrence["sessions"]
            )
        ]
        return occurrence_candidates

    def _evaluate_occurrence_teacher_conflict(self, candidate, occurrence, repair_state):
        """
        Evaluate teacher conflicts of a single occurrence
        according to the candidate placement.
        """
        teacher_conflict = 0
        teacher_schedule = repair_state["teacher_schedule"]
        day = candidate["day"]
        start_slot = candidate["start_slot"]
        sessions = occurrence["sessions"]
        current_sessions = set(sessions)
        base_time_slot = day * self.tt.slots_per_day
        for sid in sessions:
            teacher_ids = bm.nonzero(self.tt.session_teacher[sid])[0]
            duration = int(self.tt.session_duration[sid])
            sw = int(self.tt.session_start_week[sid])
            ew = int(self.tt.session_end_week[sid])
            for teacher in map(int, teacher_ids):
                for week in range(sw, ew + 1):
                    if self.tt.session_blocked_week_mask[sid, week]:
                        continue
                    for offset in range(duration):
                        time_slot = base_time_slot + start_slot + offset
                        key = (teacher, week, time_slot)
                        occupied_sessions = teacher_schedule.get(key, set())
                        other_sessions = occupied_sessions - current_sessions
                        teacher_conflict += len(other_sessions)
        return teacher_conflict

    def _evaluate_occurrence_class_conflict(self, candidate, occurrence, repair_state):
        class_conflict = 0
        class_schedule = repair_state["class_schedule"]
        day = candidate["day"]
        start_slot = candidate["start_slot"]
        sessions = occurrence["sessions"]
        current_sessions = set(sessions)
        for sid in sessions:
            class_ids = bm.nonzero(self.tt.session_class[sid])[0]
            duration = int(self.tt.session_duration[sid])
            sw = int(self.tt.session_start_week[sid])
            ew = int(self.tt.session_end_week[sid])
            for class_id in map(int, class_ids):
                for week in range(sw, ew + 1):
                    if self.tt.session_blocked_week_mask[sid, week]:
                        continue
                    for offset in range(duration):
                        slot = start_slot + offset
                        time_slot = day * self.tt.slots_per_day + slot
                        key = (class_id, week, time_slot)
                        occupied_sessions = class_schedule.get(key, set())
                        other_sessions = occupied_sessions - current_sessions
                        class_conflict += len(other_sessions)
        return class_conflict

    def _evaluate_occurrence_room_conflict(self, candidate, occurrence, repair_state):
        room_conflict = 0
        room_margin = 0
        room_usage = repair_state["room_usage"]
        day = candidate["day"]
        start_slot = candidate["start_slot"]
        sessions = occurrence["sessions"]
        for sid in sessions:
            room_types = self.tt.session_rooms[sid]
            duration = int(self.tt.session_duration[sid])
            sw = int(self.tt.session_start_week[sid])
            ew = int(self.tt.session_end_week[sid])
            for week in range(sw, ew + 1):
                if self.tt.session_blocked_week_mask[sid, week]:
                    continue
                for offset in range(duration):
                    slot = start_slot + offset
                    time_slot = day * self.tt.slots_per_day + slot
                    for room_type in room_types:
                        key = (week, time_slot, room_type)
                        demand = room_usage.get(key, 0)
                        supply = int(self.tt.num_rooms[room_type])
                        margin = supply - demand
                        room_margin += margin
                        old_overflow = max(0, demand - supply)
                        new_overflow = max(0, demand + 1 - supply)
                        room_conflict += new_overflow - old_overflow
        return room_conflict, room_margin

    def _evaluate_occurrence_teacher_forbidden(self, candidate, occurrence, repair_state):
        teacher_forbidden_conflict = 0
        day = candidate["day"]
        start_slot = candidate["start_slot"]
        time_slot = day * self.tt.slots_per_day + start_slot
        sessions = occurrence["sessions"]
        for sid in sessions:
            if self.tt.forbidden_time[sid, time_slot]:
                teacher_forbidden_conflict += 1
        return teacher_forbidden_conflict

    def _evaluate_occurrence_global_forbidden(self, candidate, occurrence, repair_state):
        global_forbidden_conflict = 0
        day = candidate["day"]
        start_slot = candidate["start_slot"]
        for sid in occurrence["sessions"]:
            duration = int(self.tt.session_duration[sid])
            sw = int(self.tt.session_start_week[sid])
            ew = int(self.tt.session_end_week[sid])
            for week in range(sw, ew + 1):
                if self.tt.session_blocked_week_mask[sid, week]:
                    continue
                for offset in range(duration):
                    slot = start_slot + offset
                    time_slot = day * self.tt.slots_per_day + slot
                    global_forbidden_conflict += self.tt.global_forbidden_time[time_slot]
        return int(global_forbidden_conflict)

    def _evaluate_occurrence_fixed_class_conflict(self, candidate, occurrence, repair_state):
        fixed_class_conflict = 0
        day = candidate["day"]
        start_slot = candidate["start_slot"]
        for sid in occurrence["sessions"]:
            classes = bm.nonzero(self.tt.session_class[sid])[0]
            duration = int(self.tt.session_duration[sid])
            sw = int(self.tt.session_start_week[sid])
            ew = int(self.tt.session_end_week[sid])
            for week in range(sw, ew + 1):
                if self.tt.session_blocked_week_mask[sid, week]:
                    continue
                for offset in range(duration):
                    slot = start_slot + offset
                    time_slot = day * self.tt.slots_per_day + slot
                    for cls in classes:
                        fixed_class_conflict += self.tt.fixed_class_time_mask[
                            week, int(cls), time_slot
                        ]
        return int(fixed_class_conflict)

    def _evaluate_occurrence_candidate(self, candidate, occurrence, repair_state):
        teacher_conflict = self._evaluate_occurrence_teacher_conflict(
            candidate, occurrence, repair_state
        )
        class_conflict = self._evaluate_occurrence_class_conflict(
            candidate, occurrence, repair_state
        )
        room_conflict, room_margin = self._evaluate_occurrence_room_conflict(
            candidate, occurrence, repair_state
        )
        teacher_forbidden_conflict = self._evaluate_occurrence_teacher_forbidden(
            candidate, occurrence, repair_state
        )
        global_forbidden_conflict = self._evaluate_occurrence_global_forbidden(
            candidate, occurrence, repair_state
        )
        fixed_class_conflict = self._evaluate_occurrence_fixed_class_conflict(
            candidate, occurrence, repair_state
        )
        score = self._evaluate_candidate_score(
            teacher_conflict,
            class_conflict,
            room_conflict,
            teacher_forbidden_conflict,
            global_forbidden_conflict,
            fixed_class_conflict,
        )
        candidate["teacher_conflict"] = teacher_conflict
        candidate["class_conflict"] = class_conflict
        candidate["room_conflict"] = room_conflict
        candidate["room_margin"] = room_margin
        candidate["teacher_forbidden_conflict"] = teacher_forbidden_conflict
        candidate["global_forbidden_conflict"] = global_forbidden_conflict
        candidate["fixed_class_conflict"] = fixed_class_conflict
        candidate["score"] = score
        return candidate

    def _apply_occurrence_candidate(self, best_candidate, occs, repair_state):
        teacher_schedule = repair_state["teacher_schedule"]
        class_schedule = repair_state["class_schedule"]
        room_usage = repair_state["room_usage"]
        day = best_candidate["day"]
        start_slot = best_candidate["start_slot"]
        for occurrence in occs:
            sessions = occurrence["sessions"]
            for sid in sessions:
                repair_state["day_s"][sid] = day
                repair_state["start_slot_s"][sid] = start_slot
                teachers = bm.where(self.tt.session_teacher[sid])[0]
                classes = bm.where(self.tt.session_class[sid])[0]
                room_types = self.tt.session_rooms[sid]
                duration = int(self.tt.session_duration[sid])
                sw = int(self.tt.session_start_week[sid])
                ew = int(self.tt.session_end_week[sid])
                for week in range(sw, ew + 1):
                    if self.tt.session_blocked_week_mask[sid, week]:
                        continue
                    for offset in range(duration):
                        slot = start_slot + offset
                        time_slot = day * self.tt.slots_per_day + slot
                        for teacher in teachers:
                            key = (int(teacher), week, time_slot)
                            teacher_schedule[key].add(sid)
                        for cls in classes:
                            key = (int(cls), week, time_slot)
                            class_schedule[key].add(sid)
                        for room_type in room_types:
                            key = (week, time_slot, room_type)
                            room_usage[key] += 1
        return repair_state

    def _repair_2spw_occurrence(self, occs, repair_state):
        occurrence_candidates = self._generate_occurrence_candidates(occs, repair_state)
        occurrence_candidates = self._evaluate_occurrence_candidates(
            occurrence_candidates, repair_state
        )
        best_candidate = self._select_best_candidate(occurrence_candidates)
        repair_state = self._apply_occurrence_candidate(best_candidate, occs, repair_state)
        return repair_state

    def _repair_2spw_occurrences(self, occs, repair_state):
        destroyed_num = len(occs)
        occurrence_num = len(occs[0]["course"]["course"]["occurrences"])
        if destroyed_num == occurrence_num:
            course = occs[0]["course"]
            repair_state = self._repair_course(course, repair_state)
        else:
            repair_state = self._repair_2spw_occurrence(occs, repair_state)
        return repair_state

    def _enumerate_3spw_occurrence_days(self, occurrence, repair_state):
        sessions = occurrence["sessions"]
        first_sid = min(sessions)
        course = occurrence["course"]
        occurrence_days = []
        for occ in course["occurrence_state"]:
            sid = min(occ["sessions"])
            occurrence_days.append((sid, occ["occurrence_index"]))
        occurrence_days.sort(key=lambda x: x[0])
        day_mapping = {occurrence_days[0][1]: 0, occurrence_days[1][1]: 2, occurrence_days[2][1]: 4}
        return [day_mapping[occurrence["occurrence_index"]]]

    def _enumerate_3spw_occurrence_placements(self, occurrence, repair_state):
        day_patterns = self._enumerate_3spw_occurrence_days(occurrence, repair_state)
        slot_patterns = self._enumerate_occurrence_start_slots(occurrence, repair_state)
        placements = self._combine_occurrence_placements(day_patterns, slot_patterns)
        return placements

    def _generate_3spw_occurrence_candidates(self, occurrence, repair_state):
        candidates = {"occurrences": [occurrence], "candidates": []}
        placements = self._enumerate_3spw_occurrence_placements(occurrence, repair_state)
        for placement in placements:
            candidate = self._build_occurrence_candidate(placement["day"], placement["start_slot"])
            candidates["candidates"].append(candidate)
        return candidates

    def _repair_3spw_occurrence(self, occurrence, repair_state):
        occurrence_candidates = self._generate_3spw_occurrence_candidates(occurrence, repair_state)
        occurrence_candidates = self._evaluate_occurrence_candidates(
            occurrence_candidates, repair_state
        )
        best_candidate = self._select_best_candidate(occurrence_candidates)
        repair_state = self._apply_occurrence_candidate(best_candidate, [occurrence], repair_state)
        return repair_state

    def _repair_3spw_occurrences(self, occs, repair_state):
        for occ in occs:
            repair_state = self._repair_3spw_occurrence(occ, repair_state)
        return repair_state

    def _repair_occurrences(self, repair_state):
        occurrences = repair_state["repair_target"]["occurrences"]
        course_groups = self._group_occurrences_by_course(occurrences)
        for course_id, occs in course_groups.items():
            course = occs[0]["course"]["course"]
            spw = len(course["occurrences"])
            if spw == 1:
                repair_state = self._repair_course(occs[0]["course"], repair_state)
            elif spw == 3:
                repair_state = self._repair_3spw_occurrences(occs, repair_state)
            elif spw == 2:
                repair_state = self._repair_2spw_occurrences(occs, repair_state)
            else:
                raise _NoFeasibleALNSCandidate(f"Unsupported spw: {spw}")
        return repair_state

    def _repair_course_destroy(self, repair_state):
        repair_target = repair_state["repair_target"]
        repair_state = self._release_courses(repair_state)
        repair_state = self._repair_courses(repair_state)
        return repair_state

    def _repair_occurrence_destroy(self, repair_state):
        occurrences = repair_state["repair_target"]["occurrences"]
        repair_state = self._release_occurrences(repair_state)
        repair_state = self._repair_occurrences(repair_state)
        return repair_state

    def _group_sessions_by_course(self, sessions):
        course_groups = defaultdict(list)
        for session in sessions:
            course_id = session["course"]["course_id"]
            course_groups[course_id].append(session)
        return list(course_groups.values())

    def _is_full_course_destroy(self, course_sessions):
        course = course_sessions[0]["course"]
        destroyed_num = len(course_sessions)
        total_num = 0
        for occurrence in course["occurrence_state"]:
            total_num += len(occurrence["sessions"])
        return destroyed_num == total_num

    def _group_sessions_by_occurrence(self, sessions):
        occurrence_groups = defaultdict(list)
        for session in sessions:
            occurrence_index = session["occurrence"]["occurrence_index"]
            occurrence_groups[occurrence_index].append(session)
        return list(occurrence_groups.values())

    def _is_full_occurrence_destroy(self, occ_sessions):
        occurrence = occ_sessions[0]["occurrence"]
        destroyed_num = len(occ_sessions)
        total_num = len(occurrence["sessions"])
        return destroyed_num == total_num

    def _enumerate_session_placements(self, session, repair_state):
        placements = []
        for day in range(self.tt.days_per_week):
            for start_slot in range(self.tt.slots_per_day):
                if start_slot % 2 != 0:
                    continue
                placements.append({"day": day, "start_slot": start_slot})
        return placements

    def _build_session_candidate(self, day, start_slot):
        candidate = {"day": day, "start_slot": start_slot}
        return candidate

    def _generate_session_candidates(self, session, repair_state):
        session_candidates = {"session": session, "candidates": []}
        placements = self._enumerate_session_placements(session, repair_state)
        for placement in placements:
            candidate = self._build_session_candidate(placement["day"], placement["start_slot"])
            session_candidates["candidates"].append(candidate)
        return session_candidates

    def _evaluate_session_same_day_conflict(self, candidate, session, repair_state):
        conflict = 0
        course = session["course"]
        current_occurrence = session["occurrence"]
        sid = session["session_id"]

        # 当前 session 在 occurrence 内的序号
        current_index = current_occurrence["sessions"].index(sid)
        candidate_day = candidate["day"]
        for occ in course["occurrence_state"]:
            if occ["occurrence_index"] == current_occurrence["occurrence_index"]:
                continue
            other_sessions = occ["sessions"]
            if current_index >= len(other_sessions):
                continue
            other_sid = other_sessions[current_index]
            other_day = repair_state["day_s"][other_sid]
            if other_day == candidate_day:
                conflict += 1
        return conflict

    def _evaluate_session_candidate_score(
        self,
        teacher_conflict,
        class_conflict,
        room_conflict,
        teacher_forbidden_conflict,
        global_forbidden_conflict,
        fixed_class_conflict,
        same_session_day_conflict,
    ):
        score = (
            self.w_teacher * teacher_conflict
            + self.w_class * class_conflict
            + self.w_room * room_conflict
            + self.w_teacher_forbidden * teacher_forbidden_conflict
            + self.w_global_forbidden * global_forbidden_conflict
            + self.w_fixed_class * fixed_class_conflict
            + 5 * same_session_day_conflict
        )
        return score

    def _evaluate_session_teacher_conflict(self, candidate, session, repair_state):
        """
        Evaluate teacher conflicts of a single session
        according to the candidate placement.
        """
        teacher_conflict = 0
        teacher_schedule = repair_state["teacher_schedule"]
        sid = session["session_id"]
        day = candidate["day"]
        start_slot = candidate["start_slot"]
        base_time_slot = day * self.tt.slots_per_day
        teacher_ids = bm.nonzero(self.tt.session_teacher[sid])[0]
        duration = int(self.tt.session_duration[sid])
        sw = int(self.tt.session_start_week[sid])
        ew = int(self.tt.session_end_week[sid])
        for teacher in map(int, teacher_ids):
            for week in range(sw, ew + 1):
                if self.tt.session_blocked_week_mask[sid, week]:
                    continue
                for offset in range(duration):
                    time_slot = base_time_slot + start_slot + offset
                    key = (teacher, week, time_slot)
                    occupied_sessions = teacher_schedule.get(key, set())
                    other_sessions = occupied_sessions - {sid}
                    teacher_conflict += len(other_sessions)
        return teacher_conflict

    def _evaluate_session_class_conflict(self, candidate, session, repair_state):
        class_conflict = 0
        class_schedule = repair_state["class_schedule"]
        sid = session["session_id"]
        day = candidate["day"]
        start_slot = candidate["start_slot"]
        class_ids = bm.nonzero(self.tt.session_class[sid])[0]
        duration = int(self.tt.session_duration[sid])
        sw = int(self.tt.session_start_week[sid])
        ew = int(self.tt.session_end_week[sid])
        for class_id in map(int, class_ids):
            for week in range(sw, ew + 1):
                if self.tt.session_blocked_week_mask[sid, week]:
                    continue
                for offset in range(duration):
                    slot = start_slot + offset
                    time_slot = day * self.tt.slots_per_day + slot
                    key = (class_id, week, time_slot)
                    occupied_sessions = class_schedule.get(key, set())
                    other_sessions = occupied_sessions - {sid}
                    class_conflict += len(other_sessions)
        return class_conflict

    def _evaluate_session_room_conflict(self, candidate, session, repair_state):
        room_conflict = 0
        room_margin = 0
        room_usage = repair_state["room_usage"]
        sid = session["session_id"]
        day = candidate["day"]
        start_slot = candidate["start_slot"]
        room_types = self.tt.session_rooms[sid]
        duration = int(self.tt.session_duration[sid])
        sw = int(self.tt.session_start_week[sid])
        ew = int(self.tt.session_end_week[sid])
        for week in range(sw, ew + 1):
            if self.tt.session_blocked_week_mask[sid, week]:
                continue
            for offset in range(duration):
                slot = start_slot + offset
                time_slot = day * self.tt.slots_per_day + slot
                for room_type in room_types:
                    key = (week, time_slot, room_type)
                    demand = room_usage.get(key, 0)
                    supply = int(self.tt.num_rooms[room_type])
                    margin = supply - demand
                    room_margin += margin
                    old_overflow = max(0, demand - supply)
                    new_overflow = max(0, demand + 1 - supply)
                    room_conflict += new_overflow - old_overflow
        return room_conflict, room_margin

    def _evaluate_session_teacher_forbidden(self, candidate, session, repair_state):
        teacher_forbidden_conflict = 0
        sid = session["session_id"]
        day = candidate["day"]
        start_slot = candidate["start_slot"]
        time_slot = day * self.tt.slots_per_day + start_slot
        if self.tt.forbidden_time[sid, time_slot]:
            teacher_forbidden_conflict += 1
        return teacher_forbidden_conflict

    def _evaluate_session_global_forbidden(self, candidate, session, repair_state):
        global_forbidden_conflict = 0
        sid = session["session_id"]
        day = candidate["day"]
        start_slot = candidate["start_slot"]
        duration = int(self.tt.session_duration[sid])
        sw = int(self.tt.session_start_week[sid])
        ew = int(self.tt.session_end_week[sid])
        for week in range(sw, ew + 1):
            if self.tt.session_blocked_week_mask[sid, week]:
                continue
            for offset in range(duration):
                slot = start_slot + offset
                time_slot = day * self.tt.slots_per_day + slot
                global_forbidden_conflict += self.tt.global_forbidden_time[time_slot]
        return int(global_forbidden_conflict)

    def _evaluate_session_fixed_class_conflict(self, candidate, session, repair_state):
        fixed_class_conflict = 0
        sid = session["session_id"]
        day = candidate["day"]
        start_slot = candidate["start_slot"]
        classes = bm.nonzero(self.tt.session_class[sid])[0]
        duration = int(self.tt.session_duration[sid])
        sw = int(self.tt.session_start_week[sid])
        ew = int(self.tt.session_end_week[sid])
        for week in range(sw, ew + 1):
            if self.tt.session_blocked_week_mask[sid, week]:
                continue
            for offset in range(duration):
                slot = start_slot + offset
                time_slot = day * self.tt.slots_per_day + slot
                for cls in classes:
                    fixed_class_conflict += self.tt.fixed_class_time_mask[week, int(cls), time_slot]
        return int(fixed_class_conflict)

    def _evaluate_session_candidate(self, candidate, session, repair_state):
        teacher_conflict = self._evaluate_session_teacher_conflict(candidate, session, repair_state)
        class_conflict = self._evaluate_session_class_conflict(candidate, session, repair_state)
        room_conflict, room_margin = self._evaluate_session_room_conflict(
            candidate, session, repair_state
        )
        teacher_forbidden_conflict = self._evaluate_session_teacher_forbidden(
            candidate, session, repair_state
        )
        global_forbidden_conflict = self._evaluate_session_global_forbidden(
            candidate, session, repair_state
        )
        fixed_class_conflict = self._evaluate_session_fixed_class_conflict(
            candidate, session, repair_state
        )
        same_session_day_conflict = self._evaluate_session_same_day_conflict(
            candidate, session, repair_state
        )
        score = self._evaluate_session_candidate_score(
            teacher_conflict,
            class_conflict,
            room_conflict,
            teacher_forbidden_conflict,
            global_forbidden_conflict,
            fixed_class_conflict,
            same_session_day_conflict,
        )
        candidate["teacher_conflict"] = teacher_conflict
        candidate["class_conflict"] = class_conflict
        candidate["room_conflict"] = room_conflict
        candidate["room_margin"] = room_margin
        candidate["teacher_forbidden_conflict"] = teacher_forbidden_conflict
        candidate["global_forbidden_conflict"] = global_forbidden_conflict
        candidate["fixed_class_conflict"] = fixed_class_conflict
        candidate["same_session_day_conflict"] = same_session_day_conflict
        candidate["score"] = score
        return candidate

    def _evaluate_session_candidates(self, session_candidates, repair_state):
        session = session_candidates["session"]
        session_candidates["candidates"] = [
            self._evaluate_session_candidate(candidate, session, repair_state)
            for candidate in session_candidates["candidates"]
            if self._is_alns_placement_available(
                session["session_id"], candidate["day"], candidate["start_slot"]
            )
        ]
        return session_candidates

    def _apply_session_candidate(self, best_candidate, session, repair_state):
        teacher_schedule = repair_state["teacher_schedule"]
        class_schedule = repair_state["class_schedule"]
        room_usage = repair_state["room_usage"]
        sid = session["session_id"]
        day = best_candidate["day"]
        start_slot = best_candidate["start_slot"]
        repair_state["day_s"][sid] = day
        repair_state["start_slot_s"][sid] = start_slot
        teachers = bm.where(self.tt.session_teacher[sid])[0]
        classes = bm.where(self.tt.session_class[sid])[0]
        room_types = self.tt.session_rooms[sid]
        duration = int(self.tt.session_duration[sid])
        sw = int(self.tt.session_start_week[sid])
        ew = int(self.tt.session_end_week[sid])
        for week in range(sw, ew + 1):
            if self.tt.session_blocked_week_mask[sid, week]:
                continue
            for offset in range(duration):
                slot = start_slot + offset
                time_slot = day * self.tt.slots_per_day + slot
                for teacher in teachers:
                    key = (int(teacher), week, time_slot)
                    teacher_schedule[key].add(sid)
                for cls in classes:
                    key = (int(cls), week, time_slot)
                    class_schedule[key].add(sid)
                for room_type in room_types:
                    key = (week, time_slot, room_type)
                    room_usage[key] += 1
        return repair_state

    def _repair_session(self, occ_sessions, repair_state):
        occ_sessions.sort(key=lambda s: s["priority"]["score"], reverse=True)
        for session in occ_sessions:
            session_candidates = self._generate_session_candidates(session, repair_state)
            session_candidates = self._evaluate_session_candidates(session_candidates, repair_state)
            best_candidate = self._select_best_candidate(session_candidates)
            repair_state = self._apply_session_candidate(best_candidate, session, repair_state)
        return repair_state

    def _repair_sessions(self, repair_state):
        sessions = repair_state["repair_target"]["sessions"]
        course_groups = self._group_sessions_by_course(sessions)
        for course_sessions in course_groups:
            if self._is_full_course_destroy(course_sessions):
                course = course_sessions[0]["course"]
                repair_state = self._repair_course(course, repair_state)
            else:
                occurrence_groups = self._group_sessions_by_occurrence(course_sessions)
                for occ_sessions in occurrence_groups:
                    occurrence = occ_sessions[0]["occurrence"]
                    if self._is_full_occurrence_destroy(occ_sessions):
                        course = occ_sessions[0]["course"]
                        spw = len(course["course"]["occurrences"])
                        if spw == 2:
                            repair_state = self._repair_2spw_occurrence([occurrence], repair_state)
                        elif spw == 3:
                            repair_state = self._repair_3spw_occurrence(occurrence, repair_state)
                        else:
                            raise _NoFeasibleALNSCandidate(f"Unsupported spw: {spw}")
                    else:
                        repair_state = self._repair_session(occ_sessions, repair_state)
        return repair_state

    def _repair_session_destroy(self, repair_state):
        repair_state = self._release_sessions(repair_state)
        repair_state = self._repair_sessions(repair_state)
        return repair_state

    def _repair(self, repair_state):
        operator = repair_state["repair_target"]["operator"]
        if operator["id"] == "O1":
            return self._repair_cluster_destroy(repair_state)
        elif operator["id"] == "O2":
            return self._repair_course_destroy(repair_state)
        elif operator["id"] == "O3":
            return self._repair_occurrence_destroy(repair_state)
        elif operator["id"] == "O4":
            return self._repair_session_destroy(repair_state)

    def _build_repair_state(self, repair_target, day_s, start_slot_s):
        day_s = bm.copy(day_s)
        start_slot_s = bm.copy(start_slot_s)
        room_usage = self._build_room_usage(day_s, start_slot_s)
        teacher_schedule = self._build_teacher_schedule(day_s, start_slot_s)
        class_schedule = self._build_class_schedule(day_s, start_slot_s)

        repair_state = {
            "repair_target": repair_target,
            "day_s": day_s,
            "start_slot_s": start_slot_s,
            "room_usage": room_usage,
            "teacher_schedule": teacher_schedule,
            "class_schedule": class_schedule,
        }
        return repair_state

    def _build_class_schedule(self, day_s, start_slot_s):
        class_schedule = defaultdict(set)
        for sid in range(self.tt.num_sessions):
            classes = bm.where(self.tt.session_class[sid])[0]
            d = int(day_s[sid])
            if d < 0:
                continue
            slot0 = int(start_slot_s[sid])
            dur = int(self.tt.session_duration[sid])
            sw = int(self.tt.session_start_week[sid])
            ew = int(self.tt.session_end_week[sid])
            for w in range(sw, ew + 1):
                if self.tt.session_blocked_week_mask[sid, w]:
                    continue
                for offset in range(dur):
                    slot = slot0 + offset
                    if slot >= self.tt.slots_per_day:
                        raise ValueError(
                            f"Invalid slot expansion: " f"session={sid}, " f"slot={slot}"
                        )
                    t = d * self.tt.slots_per_day + slot
                    for cls in classes:
                        key = (int(cls), w, t)
                        class_schedule[key].add(sid)
        return class_schedule

    def _build_teacher_schedule(self, day_s, start_slot_s):
        teacher_schedule = defaultdict(set)
        for sid in range(self.tt.num_sessions):
            teachers = bm.where(self.tt.session_teacher[sid])[0]
            d = int(day_s[sid])
            if d < 0:
                continue
            slot0 = int(start_slot_s[sid])
            dur = int(self.tt.session_duration[sid])
            sw = int(self.tt.session_start_week[sid])
            ew = int(self.tt.session_end_week[sid])
            for w in range(sw, ew + 1):
                if self.tt.session_blocked_week_mask[sid, w]:
                    continue
                for offset in range(dur):
                    slot = slot0 + offset
                    if slot >= self.tt.slots_per_day:
                        raise ValueError(
                            f"Invalid slot expansion: " f"session={sid}, " f"slot={slot}"
                        )
                    t = d * self.tt.slots_per_day + slot
                    for teacher in teachers:
                        key = (int(teacher), w, t)
                        teacher_schedule[key].add(sid)
        return teacher_schedule

    def _build_destroy_result(
        self, operator, cluster, courses=None, occurrences=None, sessions=None
    ):
        return {
            "operator": operator,
            "cluster": cluster,
            "courses": courses or [],
            "occurrences": occurrences or [],
            "sessions": sessions or [],
            "level": operator["id"],
        }

    def _destroy_cluster(self, operator, cluster_state):
        cluster = cluster_state[0]
        return self._build_destroy_result(
            operator=operator, cluster=cluster, courses=cluster["course_state"]
        )

    def _destroy_course(self, operator, cluster_state):
        cluster = cluster_state[0]
        rate = self.destroy_rates[int(bm.random.rand(1).item() * len(self.destroy_rates))]
        n = max(1, int(len(cluster["course_state"]) * rate))
        courses = cluster["course_state"][:n]
        return self._build_destroy_result(operator=operator, cluster=cluster, courses=courses)

    def _build_occurrence_destroy_targets(self, cluster):
        conflict_keys = {
            (item["course_id"], item["occurrence"]) for item in cluster["conflict_occurrences"]
        }
        occurrences = []
        for course in cluster["course_state"]:
            cid = course["course_id"]
            for occurrence in course["occurrence_state"]:
                key = (cid, occurrence["occurrence_index"])
                if key in conflict_keys:
                    occurrences.append(occurrence)
        return occurrences

    def _destroy_occurrence(self, operator, cluster_state):
        cluster = cluster_state[0]
        rate = self.destroy_rates[int(bm.random.rand(1).item() * len(self.destroy_rates))]
        occurrences = self._build_occurrence_destroy_targets(cluster)
        occurrences.sort(key=lambda occ: occ["priority"]["score"], reverse=True)
        num_destroy = max(1, int(len(occurrences) * rate))
        occurrences = occurrences[:num_destroy]
        return self._build_destroy_result(operator, cluster, occurrences=occurrences)

    def _build_session_destroy_targets(self, cluster):
        conflict_sessions = []
        for course in cluster["course_state"]:
            for occ in course["occurrence_state"]:
                for session in occ["session_state"]:
                    if session["priority"]["score"] > 0:
                        conflict_sessions.append(session)
        return conflict_sessions

    def _destroy_session(self, operator, cluster_state):
        cluster = cluster_state[0]
        sessions = self._build_session_destroy_targets(cluster)
        sessions.sort(key=lambda s: s["priority"]["score"], reverse=True)
        rate = self.destroy_rates[int(bm.random.rand(1).item() * len(self.destroy_rates))]
        num_destroy = max(1, int(len(sessions) * rate))
        sessions = sessions[:num_destroy]
        return self._build_destroy_result(operator, cluster, sessions=sessions)

    def _select_operator(self):
        weights = [operator["weight"] for operator in self.destroy_operators]
        total_weight = sum(weights)
        if total_weight <= 0:
            raise ValueError("Total operator weight must be positive.")
        r = bm.random.rand(1).item() * total_weight
        cumulative = 0.0
        for operator in self.destroy_operators:
            cumulative += operator["weight"]
            if r < cumulative:
                return operator
        return self.destroy_operators[-1]

    def _analysis(self, session_conflict):
        course_state = self._build_course_state(session_conflict)
        conflict_courses = self._get_conflict_courses(course_state)
        conflict_occurrences = self._get_conflict_occurrences(course_state)

        # Step 3：Build Conflict Graph
        graph = self._build_conflict_graph(conflict_courses, course_state)

        # Step 4: Extract Conflict Clusters
        clusters = self._extract_conflict_clusters(graph)

        # Step 5: Build Cluster State
        cluster_state = self._analyze_clusters(graph, clusters, course_state, conflict_occurrences)

        # Step 6: Compute Cluster Priority
        cluster_state = self._compute_cluster_priority(cluster_state)

        # Step 7：Analyze Courses inside Cluster
        cluster_state = self._analyze_courses(graph, cluster_state)

        # Step 8：Compute Course Priority
        cluster_state = self._compute_course_priority(cluster_state)

        # Step 9：Analyze Occurrences inside Course
        cluster_state = self._analyze_occurrences(cluster_state)

        # Step 10：Compute Occurrence Priority
        cluster_state = self._compute_occurrence_priority(cluster_state)

        # Step 11: Analyze Session
        cluster_state = self._analyze_sessions(cluster_state)

        # Step 12: Compute Session Priority
        cluster_state = self._compute_session_priority(cluster_state)
        return cluster_state

    def _compute_session_priority(self, cluster_state):
        for cluster in cluster_state:
            for course in cluster["course_state"]:
                for occurrence in course["occurrence_state"]:
                    for session in occurrence["session_state"]:
                        stat = session["statistics"]
                        score = (
                            100 * stat["global_constraints"]
                            + 80 * stat["fixed_constraints"]
                            + 20 * stat["teacher_edges"]
                            + 10 * stat["class_edges"]
                            + 5 * stat["room_constraints"]
                        )
                        session["priority"] = {
                            "score": score,
                            "global": stat["global_constraints"],
                            "fixed": stat["fixed_constraints"],
                            "teacher": stat["teacher_edges"],
                            "class": stat["class_edges"],
                            "room": stat["room_constraints"],
                        }
                    occurrence["session_state"].sort(
                        key=lambda s: s["priority"]["score"], reverse=True
                    )
        return cluster_state

    def _analyze_sessions(self, cluster_state):
        for cluster in cluster_state:
            for course in cluster["course_state"]:
                for occurrence in course["occurrence_state"]:
                    occurrence["session_state"] = self._build_session_state(occurrence)
        return cluster_state

    def _build_session_state(self, occurrence):
        session_state = []
        for sid in occurrence["sessions"]:
            statistics = self._build_session_statistics(sid, occurrence)
            session_state.append(
                {
                    "course": occurrence["course"],
                    "occurrence": occurrence,
                    "occurrence_data": occurrence["occurrence_data"],
                    "session_id": sid,
                    "statistics": statistics,
                    "priority": None,
                    "selected": False,
                }
            )
        return session_state

    def _build_session_statistics(self, sid, occurrence):
        occ = occurrence["occurrence_data"]
        profile = occ["single"].get(sid, {"global": [], "fixed": []})

        # Single
        global_constraints = len(profile["global"])
        fixed_constraints = len(profile["fixed"])

        # Pair
        teacher_edges = 0
        class_edges = 0
        for pair_key, pair_profile in occ["pair"].items():
            if sid not in pair_key:
                continue
            teacher_edges += len(pair_profile["teacher"])
            class_edges += len(pair_profile["class"])

        # Room
        room_constraints = len(occ["room"])
        return {
            "teacher_edges": teacher_edges,
            "class_edges": class_edges,
            "global_constraints": global_constraints,
            "fixed_constraints": fixed_constraints,
            "room_constraints": room_constraints,
        }

    def _compute_occurrence_priority(self, cluster_state):
        for cluster in cluster_state:
            for course in cluster["course_state"]:
                for occ in course["occurrence_state"]:
                    stat = occ["statistics"]
                    score = (
                        100 * stat["global_constraints"]
                        + 80 * stat["fixed_constraints"]
                        + 20 * stat["teacher_edges"]
                        + 10 * stat["class_edges"]
                        + 5 * stat["room_constraints"]
                        + stat["num_sessions"]
                    )
                    occ["priority"] = {
                        "score": score,
                        "global": stat["global_constraints"],
                        "fixed": stat["fixed_constraints"],
                        "teacher": stat["teacher_edges"],
                        "class": stat["class_edges"],
                        "room": stat["room_constraints"],
                        "sessions": stat["num_sessions"],
                    }
                course["occurrence_state"].sort(key=lambda o: o["priority"]["score"], reverse=True)
        return cluster_state

    def _build_occurrence_statistics(self, occ):
        teacher_edges = 0
        class_edges = 0
        global_constraints = 0
        fixed_constraints = 0
        room_constraints = len(occ["room"])
        for profile in occ["single"].values():
            global_constraints += bool(profile["global"])
            fixed_constraints += bool(profile["fixed"])
        for profile in occ["pair"].values():
            teacher_edges += bool(profile["teacher"])
            class_edges += bool(profile["class"])
        return {
            "num_sessions": len(occ["sessions"]),
            "teacher_edges": teacher_edges,
            "class_edges": class_edges,
            "global_constraints": global_constraints,
            "fixed_constraints": fixed_constraints,
            "room_constraints": room_constraints,
        }

    def _build_occurrence_state(self, course):
        occurrence_state = []
        occurrences = course["course"]["occurrences"]
        for occ_id, occ in occurrences.items():
            occurrence_statistics = self._build_occurrence_statistics(occ)
            occurrence_state.append(
                {
                    "course": course,
                    "occurrence_index": occ_id,
                    "occurrence_data": occ,
                    "sessions": occ["sessions"],
                    "statistics": occurrence_statistics,
                    "priority": None,
                    "selected": False,
                }
            )
        return occurrence_state

    def _analyze_occurrences(self, cluster_state):
        for cluster in cluster_state:
            for course in cluster["course_state"]:
                course["occurrence_state"] = self._build_occurrence_state(course)
        return cluster_state

    def _compute_course_priority(self, cluster_state):
        for cluster in cluster_state:
            for course in cluster["course_state"]:
                stat = course["statistics"]
                score = (
                    100 * stat["global_constraints"]
                    + 80 * stat["fixed_constraints"]
                    + 20 * stat["teacher_edges"]
                    + 10 * stat["class_edges"]
                    + 5 * stat["room_constraints"]
                    + 2 * stat["neighbor_count"]
                )
                course["priority"] = {
                    "score": score,
                    "global": stat["global_constraints"],
                    "fixed": stat["fixed_constraints"],
                    "teacher": stat["teacher_edges"],
                    "class": stat["class_edges"],
                    "room": stat["room_constraints"],
                    "neighbor": stat["neighbor_count"],
                }
            cluster["course_state"].sort(key=lambda c: c["priority"]["score"], reverse=True)
        return cluster_state

    def _build_cluster_course_state(self, graph, cluster):
        course_state = []
        for cid in cluster["courses"]:
            course_state.append(
                {
                    "course_id": cid,
                    "course": graph[cid]["course"],
                    "statistics": cluster["course_statistics"][cid],
                    "priority": None,
                    "selected": False,
                }
            )
        return course_state

    def _analyze_courses(self, graph, cluster_state):
        for cluster in cluster_state:
            cluster["course_state"] = self._build_cluster_course_state(graph, cluster)
        return cluster_state

    def _compute_cluster_priority(self, cluster_state):
        for cluster in cluster_state:
            stat = cluster["statistics"]
            score = (
                100 * stat["global_courses"]
                + 80 * stat["fixed_courses"]
                + 20 * stat["teacher_edges"]
                + 10 * stat["class_edges"]
                + 5 * stat["room_courses"]
                + 2 * stat["edge_count"]
                + stat["num_courses"]
            )
            cluster["priority"] = {
                "score": score,
                "global": stat["global_courses"],
                "fixed": stat["fixed_courses"],
                "teacher": stat["teacher_edges"],
                "class": stat["class_edges"],
                "room": stat["room_courses"],
                "edge": stat["edge_count"],
                "courses": stat["num_courses"],
            }
        cluster_state.sort(key=lambda c: c["priority"]["score"], reverse=True)
        return cluster_state

    def _build_cluster_statistics(self, graph, courses):
        occurrence_cnt = 0
        session_cnt = 0
        teacher_edge_cnt = 0
        class_edge_cnt = 0
        global_cnt = 0
        fixed_cnt = 0
        room_cnt = 0
        global_course_cnt = 0
        fixed_course_cnt = 0
        room_course_cnt = 0
        edge_set = set()
        for cid in courses:
            node = graph[cid]
            course = node["course"]

            # Occurrence / Session
            occurrence_cnt += len(course["occurrences"])
            for occ in course["occurrences"].values():
                session_cnt += len(occ["sessions"])

            # Intrinsic
            intrinsic = node["intrinsic"]
            global_cnt += len(intrinsic["global"])
            fixed_cnt += len(intrinsic["fixed"])
            room_cnt += len(intrinsic.get("room", []))
            if intrinsic["global"]:
                global_course_cnt += 1
            if intrinsic["fixed"]:
                fixed_course_cnt += 1
            if intrinsic.get("room", []):
                room_course_cnt += 1

            # Edge
            for nid, edge in node["neighbors"].items():
                edge_set.add(tuple(sorted((cid, nid))))
                teacher_edge_cnt += len(edge["teacher"])
                class_edge_cnt += len(edge["class"])
        return {
            "num_courses": len(courses),
            "num_occurrences": occurrence_cnt,
            "num_sessions": session_cnt,
            "neighbor_count": sum(len(graph[cid]["neighbors"]) for cid in courses),
            "edge_count": len(edge_set),
            "teacher_edges": teacher_edge_cnt,
            "class_edges": class_edge_cnt,
            "global_constraints": global_cnt,
            "fixed_constraints": fixed_cnt,
            "room_constraints": room_cnt,
            "global_courses": global_course_cnt,
            "fixed_courses": fixed_course_cnt,
            "room_courses": room_course_cnt,
        }

    def _build_course_statistics(self, graph, courses):
        statistics = {}
        for cid in courses:
            node = graph[cid]
            intrinsic = node["intrinsic"]
            teacher_edges = 0
            class_edges = 0
            for edge in node["neighbors"].values():
                teacher_edges += len(edge["teacher"])
                class_edges += len(edge["class"])
            statistics[cid] = {
                "neighbor_count": len(node["neighbors"]),
                "teacher_edges": teacher_edges,
                "class_edges": class_edges,
                "global_constraints": len(intrinsic["global"]),
                "fixed_constraints": len(intrinsic["fixed"]),
                "room_constraints": len(intrinsic.get("room", [])),
            }
        return statistics

    def _build_cluster_state(self, graph, cluster, course_state, conflict_occurrences):
        courses = cluster["courses"]
        course_set = set(courses)
        cluster_conflict_occurrences = [
            occ for occ in conflict_occurrences if occ["course_id"] in course_set
        ]
        statistics = self._build_cluster_statistics(graph, courses)
        course_statistics = self._build_course_statistics(graph, courses)
        return {
            "cluster_id": cluster["cluster_id"],
            "courses": courses,
            "statistics": statistics,
            "course_statistics": course_statistics,
            "conflict_occurrences": cluster_conflict_occurrences,
        }

    def _analyze_clusters(self, graph, clusters, course_state, conflict_occurrences):
        cluster_state = []
        for cluster in clusters:
            cluster_state.append(
                self._build_cluster_state(graph, cluster, course_state, conflict_occurrences)
            )
        return cluster_state

    def _collect_cluster(self, start, graph, visited):
        queue = deque([start])
        visited.add(start)
        courses = []
        while queue:
            cid = queue.popleft()
            courses.append(cid)
            for neighbor in graph[cid]["neighbors"]:
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                queue.append(neighbor)
        return courses

    def _extract_conflict_clusters(self, graph):
        visited = set()
        clusters = []
        cluster_id = 0
        for cid in graph:
            if cid in visited:
                continue
            courses = self._collect_cluster(cid, graph, visited)
            clusters.append({"cluster_id": cluster_id, "courses": courses})
            cluster_id += 1
        return clusters

    def _build_graph_structure(self, conflict_courses):
        graph = {}
        for course in conflict_courses:
            cid = course["course_id"]
            graph[cid] = {
                "course_id": cid,
                "course": course,
                "intrinsic": {
                    "global": [],
                    "fixed": [],
                },
                "neighbors": {},
            }
        return graph

    def _attach_intrinsic_conflicts(self, graph, conflict_courses):
        for course in conflict_courses:
            cid = course["course_id"]
            intrinsic = graph[cid]["intrinsic"]
            for occ_id, occ in course["occurrences"].items():
                for kind, conflicts in intrinsic.items():
                    details = [
                        {"session": sid, "times": profile[kind]}
                        for sid, profile in occ["single"].items()
                        if profile.get(kind)
                    ]
                    if details:
                        conflicts.append(
                            {"occurrence": occ_id, "sessions": occ["sessions"], "details": details}
                        )

    def _attach_pair_edges(self, graph, conflict_courses):
        def ensure_edge(src, dst):
            if dst not in graph[src]["neighbors"]:
                graph[src]["neighbors"][dst] = {"teacher": [], "class": [], "weight": 0}

        visited_pairs = set()
        for course in conflict_courses:
            for occ in course["occurrences"].values():
                for pair_key, profile in occ["pair"].items():
                    a, b = pair_key
                    pair = tuple(sorted((a, b)))
                    if pair in visited_pairs:
                        continue
                    visited_pairs.add(pair)
                    course_a = int(self.tt.session_of_block[a])
                    course_b = int(self.tt.session_of_block[b])

                    # 同一门课不用建边
                    if course_a == course_b:
                        continue
                    ensure_edge(course_a, course_b)
                    ensure_edge(course_b, course_a)
                    occ_a = int(self.tt.session_repeat_index[a])
                    occ_b = int(self.tt.session_repeat_index[b])
                    if profile["teacher"]:
                        edge = {
                            "occurrence_self": occ_a,
                            "occurrence_neighbor": occ_b,
                            "session_self": a,
                            "session_neighbor": b,
                            "times": profile["teacher"].copy(),
                        }
                        graph[course_a]["neighbors"][course_b]["teacher"].append(edge)
                        graph[course_b]["neighbors"][course_a]["teacher"].append(
                            {
                                "occurrence_self": occ_b,
                                "occurrence_neighbor": occ_a,
                                "session_self": b,
                                "session_neighbor": a,
                                "times": profile["teacher"].copy(),
                            }
                        )
                    if profile["class"]:
                        edge = {
                            "occurrence_self": occ_a,
                            "occurrence_neighbor": occ_b,
                            "session_self": a,
                            "session_neighbor": b,
                            "times": profile["class"].copy(),
                        }
                        graph[course_a]["neighbors"][course_b]["class"].append(edge)
                        graph[course_b]["neighbors"][course_a]["class"].append(
                            {
                                "occurrence_self": occ_b,
                                "occurrence_neighbor": occ_a,
                                "session_self": b,
                                "session_neighbor": a,
                                "times": profile["class"].copy(),
                            }
                        )

    def _attach_room_conflicts(self, graph, course_state):
        for cid, course in course_state.items():

            # 没进入 Graph，说明不是冲突课程
            if cid not in graph:
                continue
            node = graph[cid]
            for occ_id, occ in course["occurrences"].items():
                if not occ["room"]:
                    continue
                for item in occ["room"]:
                    node["intrinsic"].setdefault("room", []).append(
                        {
                            "occurrence": occ_id,
                            "sessions": occ["sessions"],
                            "details": [
                                {
                                    "room_type": item["room_type"],
                                    "capacity": item["capacity"],
                                    "load": item["load"],
                                    "overflow": item["overflow"],
                                    "week": item["week"],
                                    "day": item["day"],
                                    "slot": item["slot"],
                                }
                            ],
                        }
                    )

    def _build_conflict_graph(self, conflict_courses, course_state):
        graph = self._build_graph_structure(conflict_courses)
        self._attach_intrinsic_conflicts(graph, conflict_courses)
        self._attach_pair_edges(graph, conflict_courses)

        self._attach_room_conflicts(graph, course_state)
        return graph

    def _compute_degree(self, session_conflict, course_conflict):
        session_degree = self._compute_session_degree(session_conflict)
        occurrence_degree = self._compute_occurrence_degree(course_conflict, session_degree)
        course_degree = self._compute_course_degree(course_conflict, occurrence_degree)
        return (session_degree, occurrence_degree, course_degree)

    def _compute_course_degree(self, course_conflict, occurrence_degree):
        course_degree = {}
        for course in course_conflict.values():
            course_id = course["course_id"]
            score = 0
            for oid in course["occurrences"]:
                score += occurrence_degree[(course_id, oid)]
            course_degree[course_id] = score
        return course_degree

    def _compute_occurrence_degree(self, course_conflict, session_degree):
        occurrence_degree = {}
        for course in course_conflict.values():
            course_id = course["course_id"]
            for oid, occ in course["occurrences"].items():
                score = 0
                for sid in occ["sessions"]:
                    score += session_degree[sid]
                occurrence_degree[(course_id, oid)] = score
        return occurrence_degree

    def _get_conflict_courses(self, course_conflict):
        conflict_courses = []
        for course in course_conflict.values():
            has_conflict = False
            for occ in course["occurrences"].values():
                if occ["single"] or occ["pair"] or occ["room"]:
                    has_conflict = True
                    break
            if has_conflict:
                conflict_courses.append(course)
        return conflict_courses

    def _get_conflict_occurrences(self, course_conflict):
        conflict_occurrences = []
        for course in course_conflict.values():
            for oid, occ in course["occurrences"].items():
                if occ["single"] or occ["pair"] or occ["room"]:
                    conflict_occurrences.append(
                        {
                            "course_id": course["course_id"],
                            "course_name": course["course_name"],
                            "occurrence": oid,
                            "occ": occ,
                        }
                    )
        return conflict_occurrences

    def _get_occurrence(self, course_conflict, sid):
        course_id = int(self.tt.session_of_block[sid])
        occurrence = int(self.tt.session_repeat_index[sid])
        return course_conflict[course_id]["occurrences"][occurrence]

    def _build_course_structure(self):
        course_conflict = defaultdict(
            lambda: {
                "course_id": None,
                "course_name": None,
                "template": None,
                "occurrences": defaultdict(
                    lambda: {
                        # 静态信息
                        "sessions": [],
                        # 与 SessionConflict 保持一致
                        "single": {},
                        "pair": {},
                        "room": [],
                    }
                ),
            }
        )
        for sid in range(self.tt.num_sessions):
            course_id = int(self.tt.session_of_block[sid])
            occurrence = int(self.tt.session_repeat_index[sid])
            tpl = self.tt.templates[sid]
            if course_conflict[course_id]["template"] is None:
                course_conflict[course_id]["course_id"] = course_id
                course_conflict[course_id]["course_name"] = tpl.name.split("#")[0]
                course_conflict[course_id]["template"] = tpl
            course_conflict[course_id]["occurrences"][occurrence]["sessions"].append(sid)
        return course_conflict

    def _attach_session_conflicts(self, course_conflict, session_conflict):
        for sid, info in session_conflict["single"].items():
            if not any(info.values()):
                continue
            occ = self._get_occurrence(course_conflict, sid)
            occ["single"][sid] = {kind: times.copy() for kind, times in info.items()}
        for pair_key, info in session_conflict["pair"].items():
            a, b = pair_key
            occ_a = self._get_occurrence(course_conflict, a)
            occ_b = self._get_occurrence(course_conflict, b)
            occ_a["pair"][pair_key] = {
                "teacher": info["teacher"].copy(),
                "class": info["class"].copy(),
            }
            if occ_b is not occ_a:
                occ_b["pair"][pair_key] = {
                    "teacher": info["teacher"].copy(),
                    "class": info["class"].copy(),
                }
        for room in session_conflict["room"]:
            for sid in room["sessions"]:
                occ = self._get_occurrence(course_conflict, sid)
                occ["room"].append(room.copy())

    def _build_course_state(self, session_conflict):
        course_state = self._build_course_structure()
        self._attach_session_conflicts(course_state, session_conflict)
        return course_state

    def _is_alns_placement_available(self, sid, day, start_slot):
        duration = int(self.tt.session_duration[sid])
        if not (
            0 <= day < self.tt.days_per_week and 0 <= start_slot <= self.tt.slots_per_day - duration
        ):
            return False
        return start_slot in self.tt.allowed_slots[duration]

    def _detect_session_conflicts(self, day, start_slot):
        T = self.tt.days_per_week * self.tt.slots_per_day

        # hybrid conflict representation
        conflict_dict = {
            # session intrinsic conflict
            "single": {sid: {"global": [], "fixed": []} for sid in range(self.tt.num_sessions)},
            # pairwise interaction conflict
            "pair": {},
            # room overflow conflict
            "room": [],
        }

        # duplicate protection
        seen_pair_conflict = set()
        seen_room_conflict = set()

        # week
        for w in range(self.tt.weeks):
            week_active = (
                (self.tt.session_start_week <= w)
                & (self.tt.session_end_week >= w)
                & (~self.tt.session_blocked_week_mask[:, w])
            )

            # time bucket
            for t in range(T):
                d = t // self.tt.slots_per_day
                s = t % self.tt.slots_per_day
                active_session = []

                # active session
                for sid in range(self.tt.num_sessions):
                    if not week_active[sid]:
                        continue
                    if day[sid] != d:
                        continue
                    start = start_slot[sid]
                    dur = int(self.tt.session_duration[sid])
                    if start <= s < start + dur:
                        active_session.append(sid)
                if len(active_session) == 0:
                    continue

                # global forbidden
                if (d, s) in self.tt.global_forbidden_set:
                    for sid in active_session:
                        conflict_dict["single"][sid]["global"].append((w, d, s))

                # fixed class
                for sid in active_session:
                    cls = self.tt.session_class[sid]
                    active_classes = bm.where(cls > 0)[0]
                    hit_fixed = False
                    for cidx in active_classes:
                        cidx = int(cidx)
                        if self.tt.fixed_class_time_mask[w, cidx, t] > 0:
                            hit_fixed = True
                            break

                    # only record once
                    if hit_fixed:
                        conflict_dict["single"][sid]["fixed"].append((w, d, s))

                # teacher/class pair conflict
                if len(active_session) > 1:
                    for i in range(len(active_session)):
                        for j in range(i + 1, len(active_session)):
                            a = active_session[i]
                            b = active_session[j]
                            pair_key = (min(a, b), max(a, b), w)

                            # avoid duration duplicate
                            if pair_key in seen_pair_conflict:
                                continue
                            teacher_conflict = (
                                bm.sum(self.tt.session_teacher[a] * self.tt.session_teacher[b]) > 0
                            )
                            class_conflict = (
                                bm.sum(self.tt.session_class[a] * self.tt.session_class[b]) > 0
                            )
                            if not (teacher_conflict or class_conflict):
                                continue
                            seen_pair_conflict.add(pair_key)
                            pair_id = (min(a, b), max(a, b))
                            if pair_id not in conflict_dict["pair"]:
                                conflict_dict["pair"][pair_id] = {"teacher": [], "class": []}
                            if teacher_conflict:
                                conflict_dict["pair"][pair_id]["teacher"].append((w, d, s))
                            if class_conflict:
                                conflict_dict["pair"][pair_id]["class"].append((w, d, s))

                # room overflow
                bucket = {}
                for sid in active_session:
                    for room_type in self.tt.session_rooms[sid]:
                        if room_type == 0:
                            continue
                        if room_type not in bucket:
                            bucket[room_type] = []
                        bucket[room_type].append(sid)
                for k, sessions in bucket.items():
                    capacity = int(self.tt.num_rooms[k])
                    load = len(sessions)
                    if load <= capacity:
                        continue
                    room_key = (k, w, d, s)
                    if room_key in seen_room_conflict:
                        continue
                    seen_room_conflict.add(room_key)
                    overflow = load - capacity
                    conflict_dict["room"].append(
                        {
                            "week": w,
                            "day": d,
                            "slot": s,
                            "room_type": k,
                            "sessions": sessions,
                            "capacity": capacity,
                            "load": load,
                            "overflow": overflow,
                        }
                    )
        return conflict_dict

    def _get_conflict_sessions(self, conflict):
        conflict_sessions = set()

        # single conflict
        for sid, profile in conflict["single"].items():
            if any(profile.values()):
                conflict_sessions.add(sid)

        # pair conflict
        for pair_id in conflict["pair"]:
            a, b = pair_id
            conflict_sessions.add(a)
            conflict_sessions.add(b)

        # room conflict
        for item in conflict["room"]:
            sessions = item["sessions"]
            conflict_sessions.update(sessions)
        return sorted(conflict_sessions)

    def _compute_session_degree(self, conflict):
        degree = {sid: 0 for sid in range(self.tt.num_sessions)}

        # single conflict
        for sid, profile in conflict["single"].items():

            # global
            degree[sid] += 100 * len(profile["global"])

            degree[sid] += 80 * len(profile["fixed"])

        # pair conflict
        for pair_id, profile in conflict["pair"].items():
            a, b = pair_id
            teacher_cnt = len(profile["teacher"])
            class_cnt = len(profile["class"])
            pair_score = 20 * teacher_cnt + 10 * class_cnt
            degree[a] += pair_score
            degree[b] += pair_score

        # room conflict
        for item in conflict["room"]:
            overflow = item["overflow"]
            sessions = item["sessions"]
            for sid in sessions:
                degree[sid] += 5 * overflow
        return degree

    def _build_room_usage(self, day, start_slot):
        room_usage = defaultdict(int)
        for sid in range(self.tt.num_sessions):
            room_types = self.tt.session_rooms[sid]
            d = int(day[sid])
            slot0 = int(start_slot[sid])
            dur = int(self.tt.session_duration[sid])
            sw = int(self.tt.session_start_week[sid])
            ew = int(self.tt.session_end_week[sid])

            # active weeks
            for w in range(sw, ew + 1):

                # blocked week
                if self.tt.session_blocked_week_mask[sid, w]:
                    continue

                # duration expansion
                for offset in range(dur):
                    slot = slot0 + offset

                    # should never happen
                    if slot >= self.tt.slots_per_day:
                        raise ValueError(
                            f"Invalid slot expansion: " f"session={sid}, " f"slot={slot}"
                        )
                    t = d * self.tt.slots_per_day + slot

                    # multi-room-type support
                    for room_type in room_types:
                        key = (w, t, room_type)
                        room_usage[key] += 1
        return room_usage

    def _decide_moves(self, conflict, day, start_slot, degree, conflict_sessions, room_usage):
        decisions = []
        resolved_sessions = set()

        # Phase 1: single conflict
        for sid, profile in conflict["single"].items():
            conflict_types = [kind for kind, times in profile.items() if times]
            if not conflict_types:
                continue
            decisions.append(
                {
                    "pair": None,
                    "move": sid,
                    "stay": None,
                    "events": profile,
                    "score": (self.move_priority(sid, day, start_slot, degree), None),
                    "degree": (degree[sid], None),
                    "conflict_type": "+".join(conflict_types),
                    "conflict_types": conflict_types,
                }
            )
            resolved_sessions.add(sid)

        # Phase 2: pair conflict
        for pair_key, info in conflict["pair"].items():
            a, b = pair_key
            if a in resolved_sessions:
                continue
            if b in resolved_sessions:
                continue
            score_a = self.move_priority(a, day, start_slot, degree)
            score_b = self.move_priority(b, day, start_slot, degree)
            if score_a < score_b:
                move = a
                stay = b
            else:
                move = b
                stay = a
            if len(info["teacher"]) > 0 and len(info["class"]) > 0:
                pair_type = "teacher+class"
            elif len(info["teacher"]) > 0:
                pair_type = "teacher"
            else:
                pair_type = "class"
            decisions.append(
                self._make_decision(
                    pair=(a, b),
                    move=move,
                    stay=stay,
                    events=info,
                    score=(float(score_a), float(score_b)),
                    degree=(degree[a], degree[b]),
                    conflict_type=pair_type,
                )
            )
            resolved_sessions.add(move)

        # Phase 3: room conflict
        for info in conflict["room"]:
            sessions = info["sessions"]
            sessions = [s for s in sessions if s not in resolved_sessions]
            if len(sessions) == 0:
                continue
            capacity = int(self.tt.num_rooms[info["room_type"]])
            load = len(sessions)
            if load <= capacity:
                continue
            overflow = info["overflow"]

            # coarse ranking
            candidates = sorted(
                sessions,
                key=lambda sid: (-degree[sid], self.move_priority(sid, day, start_slot, degree)),
            )

            # adaptive top-k
            k = min(len(candidates), max(2, 2 + overflow))
            top_k = candidates[:k]

            # delta evaluation
            victim = max(
                top_k, key=lambda sid: self._delta_conflict_fast(sid, day, start_slot, room_usage)
            )

            # debug info
            debug_info = []
            for sid in sessions:
                debug_info.append(
                    {
                        "session": sid,
                        "move_priority": self.move_priority(sid, day, start_slot, degree),
                        "degree": degree[sid],
                        "delta": self._delta_conflict_fast(sid, day, start_slot, room_usage),
                        "resolved": sid in resolved_sessions,
                    }
                )
            decisions.append(
                {
                    "pair": (victim, -2),
                    "move": victim,
                    "stay": None,
                    "events": info,
                    "score": (self.move_priority(victim, day, start_slot, degree), None),
                    "degree": (degree[victim], None),
                    "conflict_type": "room",
                    "debug": debug_info,
                    "candidates": candidates,
                    "top_k": top_k,
                    "chosen": victim,
                }
            )
            resolved_sessions.add(victim)
        return decisions

    def move_priority(self, s_id, day, slot, degree):
        d = int(day[s_id])
        s = int(slot[s_id])
        duration = int(self.tt.session_duration[s_id])
        cost = 0
        for offset in range(duration):
            tt = d * self.tt.slots_per_day + (s + offset)
            if self.tt.preferred_time[s_id, tt] > 0:
                cost += 5
            if self.tt.forbidden_time[s_id, tt] > 0:
                cost -= 20
        cost += 2 * int(bm.sum(self.tt.session_class[s_id]))
        cost += 3 * int(bm.sum(self.tt.session_teacher[s_id]))
        cost += 2 * duration
        room_types = self.tt.session_rooms[s_id]
        sw = int(self.tt.session_start_week[s_id])
        for offset in range(duration):
            cur_s = s + offset
            active = self._get_active_sessions(sw, d, cur_s, day, slot)
            for k in room_types:
                used = sum(1 for other in active if k in self.tt.session_rooms[other])
                cost += 3 * used
        cost -= 0.5 * degree[s_id]
        return float(cost)

    def _get_active_sessions(self, week, d, s, day, start_slot):
        active = []
        for s_id in range(self.tt.num_sessions):
            sw = int(self.tt.session_start_week[s_id])
            ew = int(self.tt.session_end_week[s_id])
            if not (sw <= week <= ew):
                continue
            if day[s_id] != d:
                continue
            start = start_slot[s_id]
            dur = int(self.tt.session_duration[s_id])
            if start <= s < start + dur:
                active.append(s_id)
        return active

    def _delta_conflict_fast(self, s_id, day, start_slot, room_usage):
        room_types = self.tt.session_rooms[s_id]
        d = int(day[s_id])
        s = int(start_slot[s_id])
        dur = int(self.tt.session_duration[s_id])
        sw = int(self.tt.session_start_week[s_id])
        ew = int(self.tt.session_end_week[s_id])
        delta = 0
        for k in room_types:
            for w in range(sw, ew + 1):
                if self.tt.session_blocked_week_mask[s_id, w]:
                    continue
                for offset in range(dur):
                    slot = s + offset
                    t = d * self.tt.slots_per_day + slot
                    key = (w, t, k)
                    load = room_usage.get(key, 0)
                    cap = int(self.tt.num_rooms[k])
                    before = max(0, load - cap)
                    after = max(0, load - 1 - cap)
                    delta += before - after
        return delta

    def _make_decision(
        self, pair, move, stay, events, score=None, degree=None, conflict_type="normal"
    ):
        return {
            "pair": pair,
            "move": move,
            "stay": stay,
            "events": events,
            "score": score,
            "degree": degree,
            "conflict_type": conflict_type,
        }

    def _build_move_list(self, decisions, degree, day, start_slot):
        priority_order = (
            "global",
            "fixed",
            "teacher+class",
            "teacher",
            "class",
            "room",
        )
        priority = {kind: rank for rank, kind in enumerate(priority_order)}
        moves = {}
        for decision in decisions:
            conflict_types = priority.keys() & decision.get(
                "conflict_types", (decision["conflict_type"],)
            )
            if not conflict_types:
                continue
            sid = decision["move"]
            move = moves.setdefault(sid, {"session": sid, "conflict_types": set(), "decisions": []})
            move["conflict_types"].update(conflict_types)
            move["decisions"].append(decision)
        for sid, move in moves.items():
            move["degree"] = degree[sid]
            move["move_priority"] = self.move_priority(sid, day, start_slot, degree)
        return sorted(
            moves.values(),
            key=lambda move: (
                min(priority[kind] for kind in move["conflict_types"]),
                move["move_priority"],
            ),
        )

    def _apply_moves(self, move_list, day, start_slot, room_usage):

        # move_records = []
        # trajectory = []
        failure_report = []
        for item in move_list:
            s_id = item["session"]
            conflict_type = "+".join(sorted(item["conflict_types"]))
            old_d = int(day[s_id])
            old_s = int(start_slot[s_id])
            room_types = self.tt.session_rooms[s_id]
            dur = int(self.tt.session_duration[s_id])
            sw = int(self.tt.session_start_week[s_id])
            ew = int(self.tt.session_end_week[s_id])
            for w in range(sw, ew + 1):
                if self.tt.session_blocked_week_mask[s_id, w]:
                    continue
                for offset in range(dur):
                    t = old_d * self.tt.slots_per_day + (old_s + offset)
                    for room_type in room_types:
                        key = (w, t, room_type)
                        room_usage[key] -= 1
            day[s_id] = -1
            start_slot[s_id] = -1
            new_d, new_s, search_info = self._find_best_slot(
                s_id, day, start_slot, room_usage, conflict_type, old_d, old_s
            )
            move_success = search_info["success"]
            if not move_success:
                failure_report.append(
                    {
                        "session": s_id,
                        "original_day": old_d,
                        "original_slot": old_s,
                        "searched": search_info["searched"],
                        "global_reject": search_info["global_reject"],
                        "fixed_reject": search_info["fixed_reject"],
                        "teacher_reject": search_info["teacher_reject"],
                        "class_reject": search_info["class_reject"],
                        "room_reject": search_info["room_reject"],
                        "same_course_day_reject": search_info["same_course_day_reject"],
                        "best_score": search_info["best_score"],
                    }
                )
            day[s_id] = new_d
            start_slot[s_id] = new_s

            # teacher_c, class_c, room_c, forbidden_c = \
            #     self._conflict_penalty(day[None, :], start_slot[None, :])

            # total_c = teacher_c + class_c + room_c + forbidden_c
            for w in range(sw, ew + 1):
                if self.tt.session_blocked_week_mask[s_id, w]:
                    continue
                for offset in range(dur):
                    t = new_d * self.tt.slots_per_day + (new_s + offset)
                    for room_type in room_types:
                        key = (w, t, room_type)
                        room_usage[key] += 1
        self._log("\n===== AFTER REPAIR =====")
        conflict_after = self._detect_session_conflicts(day, start_slot)
        hard_conflict_rows = self._build_conflict_report_rows(conflict_after)
        num_single = sum(any(profile.values()) for profile in conflict_after["single"].values())
        num_pair = len(conflict_after["pair"])
        num_room = len(conflict_after["room"])
        total_after = num_single + num_pair + num_room
        self._log(f"单个冲突: {num_single}")
        self._log(f"成对冲突: {num_pair}")
        self._log(f"教室冲突: {num_room}")
        self._log(f"总冲突: {total_after}")
        return day, start_slot, conflict_after, failure_report, hard_conflict_rows

    def _find_best_slot(self, s_id, day, start_slot, room_usage, conflict_type, orig_d, orig_s):
        duration = int(self.tt.session_duration[s_id])
        allowed = [
            s
            for s in map(int, self.tt.allowed_slots[duration])
            if s + duration <= self.tt.slots_per_day
        ]
        best = None
        best_score = float("inf")

        # search statistics
        search_count = 0
        rejections = dict.fromkeys(
            (
                "global",
                "teacher",
                "class",
                "room",
                "fixed",
                "same_course_day",
            ),
            0,
        )

        # 主搜索
        for d in range(self.tt.days_per_week):
            for s in allowed:
                search_count += 1
                active_map = self._build_active_map(s_id, d, s, duration, day, start_slot)
                feasible, reject_reason = self._is_feasible_hard(
                    s_id,
                    d,
                    s,
                    day,
                    start_slot,
                    room_usage,
                    active_map,
                    global_constraint=True,
                    pair_constraint=True,
                    room_constraint=True,
                )
                if not feasible:
                    rejections[reject_reason] += 1
                    continue
                score = self._score_slot(s_id, d, s, day, start_slot, room_usage, active_map)
                score += 0.05 * abs(d - orig_d)
                score += 0.02 * abs(s - orig_s)
                if score < best_score:
                    best = (d, s)
                    best_score = score
        search_info = {
            "success": best is not None,
            "searched": search_count,
            **{f"{kind}_reject": count for kind, count in rejections.items()},
            "best_score": best_score if best is not None else None,
        }
        if best is None:
            return (
                orig_d,
                orig_s,
                search_info,
            )  # 极端情况：无法找到任何位置，保持原位（虽然可能仍有冲突）
        return best[0], best[1], search_info

    def _build_active_map(self, target_s_id, d, s, duration, day, start_slot):
        active_map = {}
        for offset in range(duration):
            cur_s = s + offset
            active_map[cur_s] = self._get_conflict_active_sessions(
                target_s_id, d, cur_s, day, start_slot
            )
        return active_map

    def _get_conflict_active_sessions(self, target_s_id, d, s, day, start_slot):
        active = []
        for other in range(self.tt.num_sessions):
            if other == target_s_id:
                continue
            if day[other] != d:
                continue
            if not self._overlap_weeks(target_s_id, other):
                continue
            start = start_slot[other]
            dur = int(self.tt.session_duration[other])
            if start <= s < start + dur:
                active.append(other)
        return active

    def _overlap_weeks(self, a, b):
        sa = int(self.tt.session_start_week[a])
        ea = int(self.tt.session_end_week[a])
        sb = int(self.tt.session_start_week[b])
        eb = int(self.tt.session_end_week[b])
        start = max(sa, sb)
        end = min(ea, eb)
        if start > end:
            return []
        overlap = []
        for w in range(start, end + 1):
            if self.tt.session_blocked_week_mask[a, w]:
                continue
            if self.tt.session_blocked_week_mask[b, w]:
                continue
            overlap.append(w)
        return overlap

    def _is_feasible_hard(
        self,
        s_id,
        d,
        s,
        day,
        start_slot,
        room_usage,
        active_map,
        global_constraint=True,
        pair_constraint=True,
        room_constraint=True,
        course_distribution_constraint=True,
    ):
        duration = int(self.tt.session_duration[s_id])
        if global_constraint:
            for offset in range(duration):
                if (d, s + offset) in self.tt.global_forbidden_set:
                    return False, "global"
        active_classes = bm.where(self.tt.session_class[s_id] > 0)[0]
        sw = int(self.tt.session_start_week[s_id])
        ew = int(self.tt.session_end_week[s_id])
        for offset in range(duration):
            cur_s = s + offset
            t = d * self.tt.slots_per_day + cur_s
            for w in range(sw, ew + 1):
                if self.tt.session_blocked_week_mask[s_id, w]:
                    continue
                for cidx in active_classes:
                    cidx = int(cidx)
                    if self.tt.fixed_class_time_mask[w, cidx, t] > 0:
                        return False, "fixed"
        if course_distribution_constraint:
            if self._same_course_same_day(s_id, d, day):
                return False, "same_course_day"
        if pair_constraint:
            for offset in range(duration):
                cur_s = s + offset
                active = active_map[cur_s]
                for other in active:
                    if other == s_id:
                        continue

                    # teacher
                    if bm.sum(self.tt.session_teacher[s_id] * self.tt.session_teacher[other]) > 0:
                        return False, "teacher"

                    # class
                    if bm.sum(self.tt.session_class[s_id] * self.tt.session_class[other]) > 0:
                        return False, "class"
        if room_constraint:
            sw = int(self.tt.session_start_week[s_id])
            ew = int(self.tt.session_end_week[s_id])
            for room_type in self.tt.session_rooms[s_id]:
                for w in range(sw, ew + 1):
                    if self.tt.session_blocked_week_mask[s_id, w]:
                        continue
                    for offset in range(duration):
                        cur_s = s + offset
                        t = d * self.tt.slots_per_day + cur_s
                        key = (w, t, room_type)
                        effective_load = room_usage[key]
                        required = self.tt.session_room_count[s_id, room_type]
                        if effective_load + required > self.tt.num_rooms[room_type]:
                            return False, "room"
        return True, None

    def _same_course_same_day(self, s_id, d, day):
        gid = self.tt.templates[s_id].group_id
        for other in range(self.tt.num_sessions):
            if other == s_id:
                continue
            if self.tt.templates[other].group_id != gid:
                continue
            if int(day[other]) == d:
                return True
        return False

    def _score_slot(self, s_id, d, s, day, start_slot, room_usage, active_map):
        score = 0
        duration = int(self.tt.session_duration[s_id])
        for offset in range(duration):
            if self.tt.forbidden_time[s_id, d * self.tt.slots_per_day + s + offset]:
                score += 10
        for offset in range(duration):
            if self.tt.preferred_time[s_id, d * self.tt.slots_per_day + s + offset]:
                score -= 5
        sw = int(self.tt.session_start_week[s_id])
        ew = int(self.tt.session_end_week[s_id])
        for room_type in self.tt.session_rooms[s_id]:
            for w in range(sw, ew + 1):
                if self.tt.session_blocked_week_mask[s_id, w]:
                    continue
                for offset in range(duration):
                    cur_s = s + offset
                    t = d * self.tt.slots_per_day + cur_s
                    key = (w, t, room_type)
                    load = room_usage[key]
                    util = load / max(1, self.tt.num_rooms[room_type])
                    score += 10 * util**2
        return score

    def _build_conflict_report_rows(self, conflict_dict):
        rows = []
        single_conflict_labels = (
            ("fixed", "体育课冲突"),
            ("global", "全局冲突"),
        )
        for kind, label in single_conflict_labels:
            for sid, profile in conflict_dict["single"].items():
                conflict_times = profile.get(kind)
                if not conflict_times:
                    continue
                tpl = self.tt.templates[sid]
                times = [
                    f"第{w+1}周 星期{d+1} 第{s+1}节" for w, d, s in dict.fromkeys(conflict_times)
                ]
                rows.append(
                    {
                        "冲突类型": label,
                        "课程1": tpl.name,
                        "课程2": "",
                        "教师1": "、".join(tpl.teacher_names),
                        "教师2": "",
                        "班级1": "、".join(tpl.class_names),
                        "班级2": "",
                        "冲突时间": "；".join(times),
                    }
                )
        for pair_id, profile in conflict_dict["pair"].items():
            a, b = pair_id
            tpl_a = self.tt.templates[a]
            tpl_b = self.tt.templates[b]

            # teacher conflict
            if len(profile["teacher"]) > 0:
                times = [f"第{w+1}周 星期{d+1} 第{s+1}节" for w, d, s in profile["teacher"]]
                rows.append(
                    {
                        "冲突类型": "教师冲突",
                        "课程1": tpl_a.name,
                        "课程2": tpl_b.name,
                        "教师1": "、".join(tpl_a.teacher_names),
                        "教师2": "、".join(tpl_b.teacher_names),
                        "班级1": "、".join(tpl_a.class_names),
                        "班级2": "、".join(tpl_b.class_names),
                        "冲突时间": "；".join(times),
                    }
                )

            # class conflict
            if len(profile["class"]) > 0:
                times = [f"第{w+1}周 星期{d+1} 第{s+1}节" for w, d, s in profile["class"]]
                rows.append(
                    {
                        "冲突类型": "班级冲突",
                        "课程1": tpl_a.name,
                        "课程2": tpl_b.name,
                        "教师1": "、".join(tpl_a.teacher_names),
                        "教师2": "、".join(tpl_b.teacher_names),
                        "班级1": "、".join(tpl_a.class_names),
                        "班级2": "、".join(tpl_b.class_names),
                        "冲突时间": "；".join(times),
                    }
                )

        # room conflict
        for item in conflict_dict["room"]:
            sessions = item["sessions"]
            w = item["week"]
            d = item["day"]
            s = item["slot"]
            room_type = item["room_type"]
            session_names = [self.tt.templates[sid].name for sid in sessions]
            teacher_names = ["、".join(self.tt.templates[sid].teacher_names) for sid in sessions]
            class_names = ["、".join(self.tt.templates[sid].class_names) for sid in sessions]
            rows.append(
                {
                    "冲突类型": "教室冲突",
                    "课程1": "；".join(session_names),
                    "课程2": "",
                    "教师1": "；".join(teacher_names),
                    "教师2": "",
                    "班级1": "；".join(class_names),
                    "班级2": "",
                    "冲突时间": f"第{w+1}周 " f"星期{d+1} " f"第{s+1}节 " f"(教室类型{room_type})",
                }
            )
        return rows

    def _compute_conflict_statistics(self, conflict_dict):
        teacher_sessions = set()
        class_sessions = set()
        fixed_sessions = set()

        # pair conflict
        for pair_id, profile in conflict_dict["pair"].items():
            a, b = pair_id
            if len(profile["teacher"]) > 0:
                teacher_sessions.add(a)
                teacher_sessions.add(b)
            if len(profile["class"]) > 0:
                class_sessions.add(a)
                class_sessions.add(b)

        # room conflict
        room_sessions = set()
        for item in conflict_dict["room"]:
            room_sessions.update(item["sessions"])

        # single conflict
        global_sessions = set()
        fixed_sessions = set()
        for sid, profile in conflict_dict["single"].items():
            if len(profile["global"]) > 0:
                global_sessions.add(sid)
            if len(profile["fixed"]) > 0:
                fixed_sessions.add(sid)

        # overall
        all_sessions = set()
        all_sessions |= teacher_sessions
        all_sessions |= class_sessions
        all_sessions |= room_sessions
        all_sessions |= global_sessions
        all_sessions |= fixed_sessions
        total = self.tt.num_sessions
        return {
            "pe_count": len(fixed_sessions),
            "pe_rate": len(fixed_sessions) / total,
            "teacher_count": len(teacher_sessions),
            "teacher_rate": len(teacher_sessions) / total,
            "class_count": len(class_sessions),
            "class_rate": len(class_sessions) / total,
            "room_count": len(room_sessions),
            "room_rate": len(room_sessions) / total,
            "global_count": len(global_sessions),
            "global_rate": len(global_sessions) / total,
            "fixed_count": len(fixed_sessions),
            "fixed_rate": len(fixed_sessions) / total,
            "total_count": len(all_sessions),
            "total_rate": len(all_sessions) / total,
        }
