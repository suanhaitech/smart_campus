from fealpy.backend import backend_manager as bm
from collections import defaultdict

class RepairEngine:

    def __init__(self, timetable):
        self.tt = timetable
    
    def repair(self, x):

        day_u, start_slot_u = self.tt._decode_time(x[None,:])

        day_s, start_slot_s = self.tt._expand_sessions(day_u, start_slot_u)
        
        before_teacher_conflict, \
        before_class_conflict, \
        before_room_capacity_conflict, \
        before_global_forbidden, \
        before_fixed_class_conflict = self.tt._conflict_penalty(day_s, start_slot_s)

        before_total_conflict = (
            before_teacher_conflict +
            before_class_conflict +
            before_room_capacity_conflict +
            before_global_forbidden +
            before_fixed_class_conflict
        )
        
        print("\n===== BEFORE =====")

        print(f"教师冲突: {before_teacher_conflict}")
        print(f"班级冲突: {before_class_conflict}")
        print(f"教室冲突: {before_room_capacity_conflict}")
        print(f"禁排冲突: {before_global_forbidden}")
        print(f"固定课程冲突: {before_fixed_class_conflict}")
        print(f"总冲突: {before_total_conflict}")
        
        # Step 1: 检测
        day_s = day_s[0]
        start_slot_s = start_slot_s[0]

        conflict = self._detect_conflicts(day_s, start_slot_s)
        
        num_single = sum(
            (
                len(v["global"]) > 0 or len(v["fixed"]) > 0
            )
            for v in conflict["single"].values()
        )

        num_pair = len(conflict["pair"])

        num_room = len(conflict["room"])

        total_conflict = num_single + num_pair + num_room
        
        print(f"\n===== 冲突 =====")
        print(f"单个冲突: {num_single}")
        print(f"成对冲突: {num_pair}")
        print(f"教室冲突: {num_room}")
        print(f"总冲突: {total_conflict}")
        
        # self._print_conflicts(conflict)

        # Step 2：全局
        conflict_sessions = self._get_conflict_sessions(conflict)

        print(
            f"\n===== 冲突 Session 数量: "
            f"{len(conflict_sessions)} ====="
        )

        # print([sid + 1 for sid in conflict_sessions])

        # Step 3：分析
        degree = self._compute_session_degree(conflict)
        
        room_usage = self._build_room_usage(day_s, start_slot_s)

        # Step 4：决策
        decisions = self._decide_moves(
            conflict, 
            day_s, 
            start_slot_s, 
            degree,
            conflict_sessions,
            room_usage
        )
        
        # self._print_decisions(decisions)

        move_list = self._build_move_list(
            decisions, degree, day_s, start_slot_s
        )
        #, move_records, trajectory 
        day_s, start_slot_s, conflict_after, failure_report, hard_conflict_rows = \
            self._apply_moves(move_list, day_s, start_slot_s, room_usage)
        
        # print("\n===== AFTER =====")

        # self.print_schedule_from_decoded(day_s, start_slot_s)

        day_s = day_s[None,:]
        start_slot_s = start_slot_s[None,:]

        after_teacher_conflict, \
        after_class_conflict, \
        after_room_capacity_conflict, \
        after_global_forbidden, \
        after_fixed_class_conflict = self.tt._conflict_penalty(day_s, start_slot_s)
        
        after_total_conflict = (
            after_teacher_conflict +
            after_class_conflict +
            after_room_capacity_conflict +
            after_global_forbidden +
            after_fixed_class_conflict
        )

        print("\n===== AFTER REPAIR =====")

        print(f"教师冲突: {after_teacher_conflict}")
        print(f"班级冲突: {after_class_conflict}")
        print(f"教室冲突: {after_room_capacity_conflict}")
        print(f"禁排冲突: {after_global_forbidden}")
        print(f"固定课程冲突: {after_fixed_class_conflict}")
        print(f"总冲突: {after_total_conflict}")

        conflict_statistics = \
            self._compute_conflict_statistics(conflict_after)

        repair_result = {

            "day": day_s, 
            "start_slot": start_slot_s,

            "before": { 
                "teacher": before_teacher_conflict, 
                "class": before_class_conflict, 
                "room": before_room_capacity_conflict, 
                "global": before_global_forbidden, 
                "fixed": before_fixed_class_conflict, 
                "total": before_total_conflict 
            },

            "after": { 
                "teacher": after_teacher_conflict, 
                "class": after_class_conflict, 
                "room": after_room_capacity_conflict, 
                "global": after_global_forbidden, 
                "fixed": after_fixed_class_conflict, 
                "total": after_total_conflict 
            },

            "conflict_before": conflict,
            "conflict_after": conflict_after,

            "decisions": decisions,
            "move_list": move_list,
            "degree": degree,
            "room_usage": room_usage,

            "failure_report": failure_report,
            "hard_conflict_rows": hard_conflict_rows,
            "conflict_statistics": conflict_statistics
        }

        return repair_result
    
    def _detect_conflicts(self, day, start_slot):

        T = self.tt.days_per_week * self.tt.slots_per_day

        # ==================================================
        # hybrid conflict representation
        # ==================================================
        conflict_dict = {

            # session intrinsic conflict
            "single": {
                sid: {
                    "global": [],
                    "fixed": []
                }
                for sid in range(self.tt.num_sessions)
            },

            # pairwise interaction conflict
            "pair": {},

            # room overflow conflict
            "room": []
        }

        # ==================================================
        # duplicate protection
        # ==================================================
        seen_pair_conflict = set()
        seen_room_conflict = set()

        # ==================================================
        # week
        # ==================================================
        for w in range(self.tt.weeks):

            week_active = (
                (self.tt.session_start_week <= w)
                &
                (self.tt.session_end_week >= w)
                &
                (~self.tt.session_blocked_week_mask[:, w])
            )

            # ==================================================
            # time bucket
            # ==================================================
            for t in range(T):

                d = t // self.tt.slots_per_day
                s = t % self.tt.slots_per_day

                active_session = []

                # ==================================================
                # active session
                # ==================================================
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

                # ==================================================
                # global forbidden
                # ==================================================
                if (d, s) in self.tt.global_forbidden_set:

                    for sid in active_session:

                        conflict_dict["single"][sid][
                            "global"
                        ].append((w, d, s))

                # ==================================================
                # fixed class
                # ==================================================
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

                        conflict_dict["single"][sid][
                            "fixed"
                        ].append((w, d, s))

                # ==================================================
                # teacher/class pair conflict
                # ==================================================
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
                                bm.sum(
                                    self.tt.session_teacher[a]
                                    *
                                    self.tt.session_teacher[b]
                                ) > 0
                            )

                            class_conflict = (
                                bm.sum(
                                    self.tt.session_class[a]
                                    *
                                    self.tt.session_class[b]
                                ) > 0
                            )

                            if not (
                                teacher_conflict
                                or
                                class_conflict
                            ):
                                continue

                            seen_pair_conflict.add(
                                pair_key
                            )

                            pair_id = (min(a, b), max(a, b))

                            if pair_id not in conflict_dict["pair"]:

                                conflict_dict["pair"][
                                    pair_id
                                ] = {
                                    "teacher": [],
                                    "class": []
                                }

                            if teacher_conflict:

                                conflict_dict["pair"][
                                    pair_id
                                ]["teacher"].append(
                                    (w, d, s)
                                )

                            if class_conflict:

                                conflict_dict["pair"][
                                    pair_id
                                ]["class"].append(
                                    (w, d, s)
                                )

                # ==================================================
                # room overflow
                # ==================================================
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

                    conflict_dict["room"].append({

                        "week": w,
                        "day": d,
                        "slot": s,

                        "room_type": k,

                        "sessions": sessions,

                        "capacity": capacity,
                        "load": load,
                        "overflow": overflow
                    })

        return conflict_dict
    
    def _get_conflict_sessions(self, conflict):

        conflict_sessions = set()

        # ==================================================
        # single conflict
        # ==================================================
        for sid, profile in conflict["single"].items():

            has_single_conflict = (
                len(profile["global"]) > 0
                or
                len(profile["fixed"]) > 0
            )

            if has_single_conflict:

                conflict_sessions.add(sid)

        # ==================================================
        # pair conflict
        # ==================================================
        for pair_id in conflict["pair"]:

            a, b = pair_id

            conflict_sessions.add(a)
            conflict_sessions.add(b)

        # ==================================================
        # room conflict
        # ==================================================
        for item in conflict["room"]:

            sessions = item["sessions"]

            conflict_sessions.update(sessions)

        return sorted(conflict_sessions)
    
    def _compute_session_degree(self, conflict):

        degree = {
            sid: 0
            for sid in range(self.tt.num_sessions)
        }

        # ==================================================
        # single conflict
        # ==================================================
        for sid, profile in conflict["single"].items():

            # global
            degree[sid] += (
                100 * len(profile["global"])
            )

            # fixed
            degree[sid] += (
                80 * len(profile["fixed"])
            )

        # ==================================================
        # pair conflict
        # ==================================================
        for pair_id, profile in conflict["pair"].items():

            a, b = pair_id

            teacher_cnt = len(
                profile["teacher"]
            )

            class_cnt = len(
                profile["class"]
            )

            pair_score = (
                20 * teacher_cnt
                +
                10 * class_cnt
            )

            degree[a] += pair_score
            degree[b] += pair_score

        # ==================================================
        # room conflict
        # ==================================================
        for item in conflict["room"]:

            overflow = item["overflow"]

            sessions = item["sessions"]

            for sid in sessions:

                degree[sid] += (
                    5 * overflow
                )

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

            # ==========================================
            # active weeks
            # ==========================================
            for w in range(sw, ew + 1):

                # ==========================================
                # blocked week
                # ==========================================
                if self.tt.session_blocked_week_mask[sid, w]:
                    continue

                # ==========================================
                # duration expansion
                # ==========================================
                for offset in range(dur):

                    slot = slot0 + offset

                    # should never happen
                    if slot >= self.tt.slots_per_day:

                        raise ValueError(
                            f"Invalid slot expansion: "
                            f"session={sid}, "
                            f"slot={slot}"
                        )

                    t = (d * self.tt.slots_per_day + slot)

                    # ==========================================
                    # multi-room-type support
                    # ==========================================

                    for room_type in room_types:

                        key = (w, t, room_type)

                        room_usage[key] += 1

        return room_usage
    
    def _decide_moves(
        self,
        conflict,
        day,
        start_slot,
        degree,
        conflict_sessions,
        room_usage
    ):

        decisions = []

        resolved_sessions = set()

        # ==================================================
        # Phase 1: single conflict
        # ==================================================
        for sid, profile in conflict["single"].items():

            has_global = len(profile["global"]) > 0
            has_fixed = len(profile["fixed"]) > 0

            if not (has_global or has_fixed):
                continue

            conflict_type = []

            if has_global:
                conflict_type.append("global")

            if has_fixed:
                conflict_type.append("fixed")

            decisions.append({

                "pair": None,

                "move": sid,
                "stay": None,

                "events": profile,

                "score": (
                    self.move_priority(
                        sid,
                        day,
                        start_slot,
                        degree
                    ),
                    None
                ),

                "degree": (
                    degree[sid],
                    None
                ),

                "conflict_type": "+".join(conflict_type)
            })

            resolved_sessions.add(sid)

        # ==================================================
        # Phase 2: pair conflict
        # ==================================================
        for pair_key, info in conflict["pair"].items():

            a, b = pair_key

            if a in resolved_sessions:
                continue

            if b in resolved_sessions:
                continue

            score_a = self.move_priority(
                a,
                day,
                start_slot,
                degree
            )

            score_b = self.move_priority(
                b,
                day,
                start_slot,
                degree
            )

            if score_a < score_b:

                move = a
                stay = b

            else:

                move = b
                stay = a

            if (
                len(info["teacher"]) > 0
                and
                len(info["class"]) > 0
            ):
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

                    score=(
                        float(score_a),
                        float(score_b)
                    ),

                    degree=(
                        degree[a],
                        degree[b]
                    ),

                    conflict_type=pair_type
                )
            )

            resolved_sessions.add(move)

        # ==================================================
        # Phase 3: room conflict
        # ==================================================
        for info in conflict["room"]:

            sessions = info["sessions"]

            sessions = [
                s for s in sessions
                if s not in resolved_sessions
            ]

            if len(sessions) == 0:
                continue

            capacity = int(
                self.tt.num_rooms[
                    info["room_type"]
                ]
            )

            load = len(sessions)

            if load <= capacity:
                continue

            overflow = info["overflow"]

            # ==================================================
            # coarse ranking
            # ==================================================
            candidates = sorted(

                sessions,

                key=lambda sid: (

                    -degree[sid],

                    self.move_priority(
                        sid,
                        day,
                        start_slot,
                        degree
                    )
                )
            )

            # ==================================================
            # adaptive top-k
            # ==================================================
            k = min(
                len(candidates),
                max(2, 2 + overflow)
            )

            top_k = candidates[:k]

            # ==================================================
            # delta evaluation
            # ==================================================
            victim = max(

                top_k,

                key=lambda sid:
                    self._delta_conflict_fast(
                        sid,
                        day,
                        start_slot,
                        room_usage
                    )
            )

            # ==================================================
            # debug info
            # ==================================================
            debug_info = []

            for sid in sessions:

                debug_info.append({

                    "session": sid,

                    "move_priority":
                        self.move_priority(
                            sid,
                            day,
                            start_slot,
                            degree
                        ),

                    "degree":
                        degree[sid],

                    "delta":
                        self._delta_conflict_fast(
                            sid,
                            day,
                            start_slot,
                            room_usage
                        ),

                    "resolved":
                        sid in resolved_sessions
                })

            decisions.append({

                "pair": (victim, -2),

                "move": victim,
                "stay": None,

                "events": info,

                "score": (
                    self.move_priority(
                        victim,
                        day,
                        start_slot,
                        degree
                    ),
                    None
                ),

                "degree": (
                    degree[victim],
                    None
                ),

                "conflict_type": "room",

                "debug": debug_info,

                "candidates": candidates,

                "top_k": top_k,

                "chosen": victim
            })

            resolved_sessions.add(victim)

        return decisions
    
    def move_priority(self, s_id, day, slot, degree):

        d = int(day[s_id])
        s = int(slot[s_id])

        duration = int(self.tt.session_duration[s_id])

        cost = 0

        # ---------- time preference ----------
        for offset in range(duration):

            tt = d * self.tt.slots_per_day + (s + offset)

            if self.tt.preferred_time[s_id, tt] > 0:
                cost += 5

            if self.tt.forbidden_time[s_id, tt] > 0:
                cost -= 20

        # ---------- session difficulty ----------
        cost += 2 * bm.sum(self.tt.session_class[s_id])

        cost += 3 * bm.sum(self.tt.session_teacher[s_id])

        cost += 2 * self.tt.session_duration[s_id]

        # ---------- room pressure ----------
        room_types = self.tt.session_rooms[s_id]

        sw = int(self.tt.session_start_week[s_id])

        for offset in range(duration):

            cur_s = s + offset

            active = self._get_active_sessions(sw, d, cur_s, day, slot)

            for k in room_types:

                used = sum(
                    1 for other in active
                    if k in self.tt.session_rooms[other]
                )

                cost += 3 * used

        # ---------- conflict degree ----------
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
    
    def _delta_conflict_fast(
        self,
        s_id,
        day,
        start_slot,
        room_usage
    ):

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

                    delta += (before - after)

        return delta
    
    def _make_decision(
        self,
        pair,
        move,
        stay,
        events,
        score=None,
        degree=None,
        conflict_type="normal"
    ):

        return {

            "pair": pair,

            "move": move,
            "stay": stay,

            "events": events,

            "score": score,

            "degree": degree,

            "conflict_type": conflict_type
        }
    
    def _build_move_list(
        self,
        decisions,
        degree,
        day,
        start_slot
    ):

        valid_types = {

            "global",
            "fixed",

            "teacher",
            "class",
            "teacher+class",

            "room"
        }

        priority_order = [

            # hard constraint
            "global",
            "fixed",

            # resource conflict
            "teacher+class",
            "teacher",
            "class",

            # soft structural
            "room"
        ]

        groups = defaultdict(list)

        # ==================================================
        # collect
        # ==================================================
        for d in decisions:

            t = d["conflict_type"]

            if t not in valid_types:
                continue

            groups[t].append({

                "session": d["move"],

                "conflict_type": t,

                "decision": d
            })

        move_list = []

        # ==================================================
        # priority scheduling
        # ==================================================
        for t in priority_order:

            raw = groups[t]

            # ----------------------------------------------
            # aggregate by session
            # ----------------------------------------------
            unique_map = {}

            for item in raw:

                s_id = item["session"]

                if s_id not in unique_map:

                    unique_map[s_id] = {

                        "session": s_id,

                        "conflict_types": set(),

                        "decisions": []
                    }

                unique_map[s_id]["conflict_types"].add(
                    item["conflict_type"]
                )

                unique_map[s_id]["decisions"].append(
                    item["decision"]
                )

            unique = list(unique_map.values())

            # ----------------------------------------------
            # sort by move cost
            # ----------------------------------------------
            unique = sorted(

                unique,

                key=lambda item:

                    self.move_priority(
                        item["session"],
                        day,
                        start_slot,
                        degree
                    )
            )

            # ----------------------------------------------
            # enrich
            # ----------------------------------------------
            for item in unique:

                s_id = item["session"]

                item["degree"] = degree[s_id]

                item["move_priority"] = self.move_priority(

                    s_id,

                    day,

                    start_slot,

                    degree
                )

            move_list.extend(unique)

        return move_list
    
    def _apply_moves(self, move_list, day, start_slot, room_usage):

        # move_records = []
        # trajectory = []
        failure_report = []

        for item in move_list:

            s_id = item["session"]

            conflict_types = item["conflict_types"]

            conflict_type = "+".join(
                sorted(item["conflict_types"])
            )

            old_d = int(day[s_id])
            old_s = int(start_slot[s_id])

            room_types = self.tt.session_rooms[s_id]

            dur = int(self.tt.session_duration[s_id])

            sw = int(self.tt.session_start_week[s_id])
            ew = int(self.tt.session_end_week[s_id])

            for w in range (sw, ew + 1):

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

                failure_report.append({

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

                    "best_score": search_info["best_score"]
                })


            # print(
            #     f"[MOVE] "
            #     f"Session {s_id+1} | "
            #     f"{conflict_type} | "
            #     f"({old_d+1},{old_s+1}) "
            #     f"→ "
            #     f"({new_d+1},{new_s+1})"
            # )
            
            day[s_id] = new_d
            start_slot[s_id] = new_s

            # teacher_c, class_c, room_c, forbidden_c = \
            #     self._conflict_penalty(day[None, :], start_slot[None, :])

            # total_c = teacher_c + class_c + room_c + forbidden_c

            for w in range (sw, ew + 1):

                if self.tt.session_blocked_week_mask[s_id, w]:
                    continue

                for offset in range(dur):

                    t = new_d * self.tt.slots_per_day + (new_s + offset)

                    for room_type in room_types:

                        key = (w, t, room_type)

                        room_usage[key] += 1

        print("\n===== AFTER REPAIR =====")

        conflict_after = self._detect_conflicts(day, start_slot)

        hard_conflict_rows = self._build_conflict_report_rows(conflict_after)

        num_single = sum(
            (
                len(v["global"]) > 0
                or
                len(v["fixed"]) > 0
            )
            for v in conflict_after["single"].values()
        )

        num_pair = len(conflict_after["pair"])

        num_room = len(conflict_after["room"])

        total_after = num_single + num_pair + num_room

        print(f"单个冲突: {num_single}")
        print(f"成对冲突: {num_pair}")
        print(f"教室冲突: {num_room}")
        print(f"总冲突: {total_after}")

        # self._print_conflicts(conflict_after)
        
        return day, start_slot, conflict_after, failure_report, hard_conflict_rows#, move_records, trajectory
    
    def _find_best_slot(
            self, s_id, day, start_slot, room_usage, 
            conflict_type, orig_d, orig_s
        ):

        duration = int(self.tt.session_duration[s_id])
        allowed = [
            s for s in self.tt.allowed_slots[duration]
            if s + duration <= self.tt.slots_per_day
        ]

        best = None
        best_score = float("inf")

        # ======================================
        # search statistics
        # ======================================

        search_count = 0

        global_reject = 0
        teacher_reject = 0
        class_reject = 0
        room_reject = 0
        fixed_reject = 0
        same_course_day_reject = 0

        # 主搜索
        for d in range(self.tt.days_per_week):
            for s in allowed:

                search_count += 1
                
                active_map = self._build_active_map(
                    s_id, d, s, duration, day, start_slot
                )
                
                # ---------- 硬约束 ----------
                feasible, reject_reason = \
                    self._is_feasible_hard(
                    s_id, d, s, day, start_slot, room_usage, active_map,
                    global_constraint=True,
                    pair_constraint=True,
                    room_constraint=True
                    )
                
                if not feasible:

                    if reject_reason == "global":
                        global_reject += 1
                    elif reject_reason == "teacher":
                        teacher_reject += 1
                    elif reject_reason == "class":
                        class_reject += 1
                    elif reject_reason == "room":
                        room_reject += 1
                    elif reject_reason == "fixed":
                        fixed_reject += 1
                    elif reject_reason == "same_course_day":
                        same_course_day_reject += 1

                    continue

                # ---------- 打分 ----------
                score = self._score_slot(
                    s_id, d, s, 
                    day, start_slot, 
                    room_usage, active_map
                )

                score += 0.05 * abs(d - orig_d) 
                score += 0.02 * abs(s - orig_s)
                
                if score < best_score:
                    best = (d, s)
                    best_score = score

        # ---------- fallback ----------
        if best is None:
            # 找不到无冲突位置 → 允许轻微冲突
            for d in range(self.tt.days_per_week):
                for s in allowed:

                    active_map = self._build_active_map(
                        s_id, d, s, duration, day, start_slot
                    )

                    feasible, reject_reason = \
                        self._is_feasible_hard(
                        s_id, d, s, day, start_slot, room_usage, active_map,
                        global_constraint=True,
                        pair_constraint=True,
                        room_constraint=True
                        )
                    
                    if not feasible:
                        
                        if reject_reason == "global":
                            global_reject += 1
                        elif reject_reason == "teacher":
                            teacher_reject += 1
                        elif reject_reason == "class":
                            class_reject += 1
                        elif reject_reason == "room":
                            room_reject += 1
                        elif reject_reason == "fixed":
                            fixed_reject += 1
                        elif reject_reason == "same_course_day":
                            same_course_day_reject += 1

                        continue
                    
                    score = self._score_slot(
                        s_id, d, s, day, start_slot, room_usage, active_map,
                        allow_violation=True
                    )

                    score += 0.05 * abs(d - orig_d) 
                    score += 0.02 * abs(s - orig_s)

                    if score < best_score:
                        best = (d, s)
                        best_score = score
        
        search_info = {
            "success": best is not None,
            "searched": search_count,
            "global_reject": global_reject,
            "teacher_reject": teacher_reject,
            "class_reject": class_reject,
            "room_reject": room_reject,
            "fixed_reject": fixed_reject,
            "same_course_day_reject": same_course_day_reject,
            "best_score": best_score if best is not None else None
        }
        
        if best is None:
            return orig_d, orig_s, search_info  # 极端情况：无法找到任何位置，保持原位（虽然可能仍有冲突）
        
        return best[0], best[1], search_info
    
    def _build_active_map(
        self,
        target_s_id,
        d,
        s,
        duration,
        day,
        start_slot
    ):

        active_map = {}

        for offset in range(duration):

            cur_s = s + offset

            active_map[cur_s] = self._get_conflict_active_sessions(
                target_s_id, d, cur_s, day, start_slot
            )

        return active_map
    
    def _get_conflict_active_sessions(
        self,
        target_s_id,
        d,
        s,
        day,
        start_slot
    ):

        active = []

        for other in range(self.tt.num_sessions):

            if other == target_s_id:
                continue

            if day[other] != d:
                continue

            if not self._overlap_weeks(
                target_s_id,
                other
            ):
                continue

            start = start_slot[other]

            dur = int(
                self.tt.session_duration[other]
            )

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
            self, s_id, d, s, 
            day, start_slot, 
            room_usage, active_map,
            global_constraint=True,
            pair_constraint=True,
            room_constraint=True,
            course_distribution_constraint=True
        ):

        duration = int(self.tt.session_duration[s_id])

        # ---------- global forbidden ----------
        if global_constraint:
            for offset in range(duration):
                if (d, s + offset) in self.tt.global_forbidden_set:
                    return False, "global"

        # ---------- fixed course ----------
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
        
        # ---------- same course day ----------
        if course_distribution_constraint:

            if self._same_course_same_day(
                s_id,
                d,
                day
            ):
                return False, "same_course_day"
        
        # ---------- teacher / class ----------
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
                
        # ---------- room capacity ----------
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

                        if effective_load >= self.tt.num_rooms[room_type]:
                            return False, "room"

        return True, None
    
    def _same_course_same_day(self, s_id, d, day):

        gid = self.tt.templates[s_id].group_id

        for other in range(self.tt.num_sessions):

            if other == s_id:
                continue

            if (
                self.tt.templates[other].group_id
                != gid
            ):
                continue

            if int(day[other]) == d:

                # print(
                #     "[SAME DAY]",
                #     s_id + 1,
                #     other + 1,
                #     self.templates[s_id].group_id,
                #     f"day={d+1}"
                # )

                return True

        return False
    
    def _score_slot(
            self, s_id, d, s, 
            day, start_slot, 
            room_usage, active_map,
            allow_violation=False
        ):

        score = 0

        duration = int(self.tt.session_duration[s_id])

        # ---------- forbidden（软约束） ----------
        for offset in range(duration):
            if self.tt.forbidden_time[s_id, d * self.tt.slots_per_day + s + offset]:
                score += 10

        # ---------- preference ----------
        for offset in range(duration):
            if self.tt.preferred_time[s_id, d * self.tt.slots_per_day + s + offset]:
                score -= 5

        # ---------- 轻量冲突惩罚（fallback用） ----------
        if allow_violation:

            for offset in range(duration):

                cur_s = s + offset
                active = active_map[cur_s]

                for other in active:

                    if other == s_id:
                        continue

                    # teacher
                    if bm.sum(self.tt.session_teacher[s_id] * self.tt.session_teacher[other]) > 0:
                        score += 50

                    # class
                    if bm.sum(self.tt.session_class[s_id] * self.tt.session_class[other]) > 0:
                        score += 50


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

                    util = (
                        load /
                        max(1, self.tt.num_rooms[room_type])
                    )

                    score += 10 * util**2

        return score
    
    def _build_conflict_report_rows(self, conflict_dict):

        rows = []

        # ------------------------
        # fixed conflict
        # ------------------------
        for sid, profile in conflict_dict["single"].items():

            if len(profile["fixed"]) == 0:
                continue

            tpl = self.tt.templates[sid]

            times = [
                f"第{w+1}周 星期{d+1} 第{s+1}节"
                for w, d, s in profile["fixed"]
            ]

            rows.append({

                "冲突类型": "体育课冲突",

                "课程1": tpl.name,
                "课程2": "",

                "教师1": "、".join(tpl.teacher_names),
                "教师2": "",

                "班级1": "、".join(tpl.class_names),
                "班级2": "",

                "冲突时间": "；".join(times)

            })

        # ------------------------
        # global conflict
        # ------------------------
        for sid, profile in conflict_dict["single"].items():

            if len(profile["global"]) == 0:
                continue

            tpl = self.tt.templates[sid]

            times = [
                f"第{w+1}周 星期{d+1} 第{s+1}节"
                for w, d, s in profile["global"]
            ]

            rows.append({

                "冲突类型": "全局冲突",

                "课程1": tpl.name,
                "课程2": "",

                "教师1": "、".join(tpl.teacher_names),
                "教师2": "",

                "班级1": "、".join(tpl.class_names),
                "班级2": "",

                "冲突时间": "；".join(times)

            })
        
        for pair_id, profile in conflict_dict["pair"].items():

            a, b = pair_id

            tpl_a = self.tt.templates[a]
            tpl_b = self.tt.templates[b]

            # ------------------------
            # teacher conflict
            # ------------------------
            if len(profile["teacher"]) > 0:

                times = [
                    f"第{w+1}周 星期{d+1} 第{s+1}节"
                    for w, d, s in profile["teacher"]
                ]

                rows.append({

                    "冲突类型": "教师冲突",

                    "课程1": tpl_a.name,
                    "课程2": tpl_b.name,

                    "教师1": "、".join(tpl_a.teacher_names),
                    "教师2": "、".join(tpl_b.teacher_names),

                    "班级1": "、".join(tpl_a.class_names),
                    "班级2": "、".join(tpl_b.class_names),

                    "冲突时间": "；".join(times)

                })

            # ------------------------
            # class conflict
            # ------------------------
            if len(profile["class"]) > 0:

                times = [
                    f"第{w+1}周 星期{d+1} 第{s+1}节"
                    for w, d, s in profile["class"]
                ]

                rows.append({

                    "冲突类型": "班级冲突",

                    "课程1": tpl_a.name,
                    "课程2": tpl_b.name,

                    "教师1": "、".join(tpl_a.teacher_names),
                    "教师2": "、".join(tpl_b.teacher_names),

                    "班级1": "、".join(tpl_a.class_names),
                    "班级2": "、".join(tpl_b.class_names),

                    "冲突时间": "；".join(times)

                })

        # ------------------------
        # room conflict
        # ------------------------
        for item in conflict_dict["room"]:
            
            sessions = item["sessions"]

            w = item["week"]
            d = item["day"]
            s = item["slot"]

            room_type = item["room_type"]

            session_names = [
                self.tt.templates[sid].name
                for sid in sessions
            ]

            teacher_names = [
                "、".join(self.tt.templates[sid].teacher_names)
                for sid in sessions
            ]

            class_names = [
                "、".join(self.tt.templates[sid].class_names)
                for sid in sessions
            ]

            rows.append({

                "冲突类型": "教室冲突",

                "课程1": "；".join(session_names),
                "课程2": "",

                "教师1": "；".join(teacher_names),
                "教师2": "",

                "班级1": "；".join(class_names),
                "班级2": "",

                "冲突时间":
                    f"第{w+1}周 "
                    f"星期{d+1} "
                    f"第{s+1}节 "
                    f"(教室类型{room_type})"
            })

        return rows
    
    def _compute_conflict_statistics(self, conflict_dict):

        teacher_sessions = set()
        class_sessions = set()
        fixed_sessions = set()

        # -------------------------
        # pair conflict
        # -------------------------
        for pair_id, profile in conflict_dict["pair"].items():

            a, b = pair_id

            if len(profile["teacher"]) > 0:

                teacher_sessions.add(a)
                teacher_sessions.add(b)

            if len(profile["class"]) > 0:

                class_sessions.add(a)
                class_sessions.add(b)

        # -------------------------
        # room conflict
        # -------------------------
        room_sessions = set()

        for item in conflict_dict["room"]:

            room_sessions.update(item["sessions"])

        # -------------------------
        # single conflict
        # -------------------------
        global_sessions = set()
        fixed_sessions = set()

        for sid, profile in conflict_dict["single"].items():

            if len(profile["global"]) > 0:
                global_sessions.add(sid)

            if len(profile["fixed"]) > 0:
                fixed_sessions.add(sid)

        # -------------------------
        # overall
        # -------------------------
        all_sessions = set()

        all_sessions |= teacher_sessions
        all_sessions |= class_sessions
        all_sessions |= room_sessions
        all_sessions |= global_sessions
        all_sessions |= fixed_sessions

        total = self.tt.num_sessions

        return {
            "global_count": len(global_sessions),
            "global_rete": len(global_sessions) / total,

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
            "total_rate": len(all_sessions) / total
        }