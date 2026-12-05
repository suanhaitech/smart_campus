from fealpy.backend import backend_manager as bm


class SessionRoomLowerBoundAnalyzer:

    def __init__(
        self,
        session_start_week,
        session_end_week,

        session_duration,
        session_teacher,
        session_class,
        session_rooms,

        weeks,
        days_per_week,
        slots_per_day,

        global_forbidden_time=None
    ):

        self.session_start_week = session_start_week
        self.session_end_week = session_end_week

        self.session_duration = session_duration
        self.session_teacher = session_teacher
        self.session_class = session_class
        self.session_rooms = session_rooms

        self.weeks = weeks
        self.days_per_week = days_per_week
        self.slots_per_day = slots_per_day

        self.num_sessions = session_duration.shape[0]

        self.slots_per_week = (
            days_per_week * slots_per_day
        )

        room_set = set()

        for rooms in self.session_rooms:
            room_set.update(rooms)

        self.room_types = max(room_set) + 1

        self.global_forbidden_time = global_forbidden_time

        if global_forbidden_time is None:
            self.available_slots_per_week = (
                self.slots_per_week
            )
        else:
            self.available_slots_per_week = int(
                self.slots_per_week
                - bm.sum(global_forbidden_time)
            )

    def _sessions_conflict(self, i, j):

        class_conflict = bm.any(
            self.session_class[i]
            &
            self.session_class[j]
        )

        teacher_conflict = bm.any(
            self.session_teacher[i]
            &
            self.session_teacher[j]
        )

        return bool(class_conflict or teacher_conflict)
    
    def _can_place(
        self,
        room_schedule,
        week,
        start_slot,
        duration,
        session_idx
    ):


        end_slot = start_slot + duration

        if end_slot > self.slots_per_week:
            return False

        # ---------------------------------
        # global forbidden time
        # ---------------------------------
        if self.global_forbidden_time is not None:

            if bm.any(
                self.global_forbidden_time[start_slot:end_slot]
                == 1
            ):
                return False

        # ---------------------------------
        # conflict check
        # ---------------------------------
        for t in range(start_slot, end_slot):

            existing = room_schedule[week][t]

            if existing is None:
                continue

            if self._sessions_conflict(
                session_idx,
                existing
            ):
                return False

        return True
    
    def _place_session(
        self,
        room_schedule,
        week,
        start_slot,
        duration,
        session_idx
    ):


        end_slot = start_slot + duration

        for t in range(start_slot, end_slot):
            room_schedule[week][t] = session_idx
    
    def step1_workload_lb(self):

        weeks_idx = bm.arange(self.weeks)

        active = (
            (self.session_start_week[:, None] <= weeks_idx)
            &
            (weeks_idx <= self.session_end_week[:, None])
        )

        load_sw = (
            active
            * self.session_duration[:, None]
        )

        r1 = []

        for k in range(self.room_types):

            mask_k = bm.array(
                [
                    k in rooms
                    for rooms in self.session_rooms
                ],
                dtype=bm.int32
            )[:, None]

            load_kw = bm.sum(
                load_sw * mask_k,
                axis=0
            )

            lb_kw = (
                load_kw
                + self.available_slots_per_week
                - 1
            ) // self.available_slots_per_week

            r1.append(int(bm.max(lb_kw)))

            count = sum(
                1
                for rooms in self.session_rooms
                if k in rooms
            )

        return r1

    def step2_conflict_lb(self):

        r2 = []

        for k in range(self.room_types):

            # ---------------------------------
            # sessions requiring room type k
            # ---------------------------------
            idx = [
                i
                for i, rooms in enumerate(self.session_rooms)
                if k in rooms
            ]

            if len(idx) == 0:
                r2.append(0)
                continue

            total = len(idx)
            
            max_conflict = 0

            # ---------------------------------
            # pairwise conflict analysis
            # ---------------------------------
            for cnt, i in enumerate(idx):

                if cnt % 20 == 0:
                    print(
                        f"[step2] room_type={k} "
                        f"{cnt}/{total} "
                        f"({100*cnt/total:.1f}%)"
                    )

                degree = 0

                Ci = self.session_class[i]
                Ti = self.session_teacher[i]

                Wi_start = self.session_start_week[i]
                Wi_end = self.session_end_week[i]

                for j in idx:

                    if i == j:
                        continue

                    # -------------------------
                    # week overlap
                    # -------------------------
                    overlap = not (
                        Wi_end < self.session_start_week[j]
                        or
                        self.session_end_week[j] < Wi_start
                    )

                    if not overlap:
                        continue

                    # -------------------------
                    # class conflict
                    # -------------------------
                    class_conflict = bm.any(
                        Ci & self.session_class[j]
                    )

                    # -------------------------
                    # teacher conflict
                    # -------------------------
                    teacher_conflict = bm.any(
                        Ti & self.session_teacher[j]
                    )

                    if class_conflict or teacher_conflict:
                        degree += 1

                max_conflict = max(
                    max_conflict,
                    degree
                )

            # ---------------------------------
            # clique-like lower bound
            # ---------------------------------
            lb_k = max_conflict + 1

            print(
                f"[step2] room_type={k} "
                f"sessions={len(idx)} "
                f"lb={lb_k}"
            )

            r2.append(int(lb_k))

        return r2
    
    def step3_constructive(self, r1, r2):

        R_lb = [
            max(a, b)
            for a, b in zip(r1, r2)
        ]

        R_con = []

        for k in range(self.room_types):

            # ---------------------------------
            # sessions requiring room type k
            # ---------------------------------
            idx = [
                i
                for i, rooms in enumerate(self.session_rooms)
                if k in rooms
            ]

            if len(idx) == 0:
                R_con.append(0)
                continue

            # ---------------------------------
            # difficult sessions first
            # ---------------------------------
            sessions = sorted(
                [int(i) for i in idx],
                key=lambda i: (
                    -int(self.session_duration[i]),
                    int(self.session_end_week[i])
                    - int(self.session_start_week[i])
                )
            )

            R_try = R_lb[k]

            print(
                f"[step3] room_type={k} "
                f"sessions={len(sessions)} "
                f"initial_R={R_try}"
            )

            while True:

                print(
                    f"[step3] room_type={k} "
                    f"trying R={R_try}"
                )

                # ---------------------------------
                # room schedules
                #
                # room -> week -> slot
                # ---------------------------------
                schedules = [
                    [
                        [None for _ in range(self.slots_per_week)]
                        for _ in range(self.weeks)
                    ]
                    for _ in range(R_try)
                ]

                success = True

                # ---------------------------------
                # place sessions greedily
                # ---------------------------------
                for cnt, i in enumerate(sessions):

                    if cnt % 20 == 0:
                        print(
                            f"[step3] room_type={k} "
                            f"R={R_try} "
                            f"{cnt}/{len(sessions)}"
                        )


                    duration = int(
                        self.session_duration[i]
                    )

                    w_start = int(
                        self.session_start_week[i]
                    )

                    w_end = int(
                        self.session_end_week[i]
                    )

                    placed = False

                    for r in range(R_try):

                        if placed:
                            break

                        for w in range(w_start, w_end + 1):

                            if placed:
                                break

                            for s in range(
                                self.slots_per_week - duration + 1
                            ):

                                if self._can_place(
                                    schedules[r],
                                    w,
                                    s,
                                    duration,
                                    i
                                ):

                                    self._place_session(
                                        schedules[r],
                                        w,
                                        s,
                                        duration,
                                        i
                                    )

                                    placed = True
                                    break

                    if not placed:
                        print(
                            f"[step3] room_type={k} "
                            f"R={R_try} "
                            f"failed at session={i}"
                        )
                        success = False
                        break

                if success:
                    R_con.append(R_try)
                    break

                R_try += 1
                
                print(
                    f"[step3] room_type={k} "
                    f"increase R -> {R_try}"
                )

        R_con = [r + 1 for r in R_con]
        
        return R_con
    
    def analyze(self):

        r1 = self.step1_workload_lb()
        r2 = self.step2_conflict_lb()
        r3 = self.step3_constructive(r1, r2)

        r3 = [r + 2 for r in r3]

        return bm.array(r3, dtype=bm.int32)