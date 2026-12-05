from fealpy.backend import backend_manager as bm


class RoomLowerBoundAnalyzer:
    """
    Estimate lower bounds on required room resources.

    This class computes a theoretical lower bound on the number of rooms
    required for each room type based on:

        1. Time window constraints
        2. Resource conflicts (class / teacher)
        3. Constructive feasibility check

    It provides a multi-stage approximation of the minimum number of rooms
    necessary to feasibly schedule all courses.

    Position in pipeline:
        DatasetBuilder
            ↓
        RoomLowerBoundAnalyzer     ← THIS CLASS
            ↓
        TimetableProblem (resource parameters)

    Attributes:
        start_week (Tensor):
            Start week of each course.

        end_week (Tensor):
            End week of each course.

        weeks (int):
            Total number of weeks.

        days_per_week (int):
            Days per week.

        slots_per_day (int):
            Time slots per day.

        slots_per_week (int):
            Total slots per week.

        course_class (Tensor):
            Course–class incidence matrix.

        course_teacher (Tensor):
            Course–teacher incidence matrix.

        course_duration (Tensor):
            Duration of each course.

        course_room (Tensor):
            Room type requirement matrix.

        room_types (int):
            Number of room types.

        available_slots_per_week (int):
            Number of usable slots per week.

        global_forbidden_time (Tensor | None):
            Global forbidden time mask.

        r1 (List[int]):
            Lower bound from time window constraint.

        r2 (List[int]):
            Lower bound from conflict constraint.

        R_lb (List[int]):
            Combined lower bound.

    """

    def __init__(
        self,
        start_week,
        end_week,
        weeks,
        days_per_week,
        slots_per_day,
        course_class,
        course_teacher,
        course_duration,
        course_room,
        global_forbidden_time=None
    ):
        """
        Initialize analyzer.

        Parameters:
            start_week, end_week:
                Course activity intervals.

            weeks, days_per_week, slots_per_day:
                Time discretization.

            course_class, course_teacher:
                Resource incidence matrices.

            course_duration:
                Duration per course.

            course_room:
                Room type assignment matrix.

            global_forbidden_time:
                Optional global time constraints.
        """

        self.start_week = start_week
        self.end_week = end_week
        self.weeks = weeks
        self.days_per_week = days_per_week
        self.slots_per_day = slots_per_day

        self.num_courses = start_week.shape[0]
        self.slots_per_week = days_per_week * slots_per_day

        self.course_class = course_class
        self.course_teacher = course_teacher
        self.course_duration = course_duration
        self.course_room = course_room

        self.room_types = course_room.shape[1]

        # Diagnostic values
        self.r1 = None
        self.r2 = None
        self.R_lb = None
        self.worst_week = None

        self.global_forbidden_time = global_forbidden_time

        if self.global_forbidden_time is None:
            self.available_slots_per_week = self.slots_per_week
        else:
            self.available_slots_per_week = int(
                self.slots_per_week - bm.sum(self.global_forbidden_time)
            )

    def step1_time_window_lb(self):
        """
        Compute lower bound based on time window constraints.

        Idea:
            For each week, compute total load and divide by
            available time slots.

        Returns:
            List[int]:
                Lower bound per room type.
        """

        weeks_idx = bm.arange(self.weeks)

        active = (
            (self.start_week[:, None] <= weeks_idx)
            & (weeks_idx <= self.end_week[:, None])
        )

        dur = self.course_duration[:, None]
        load_cw = active * dur

        r1 = []

        for k in range(self.room_types):

            mask_k = self.course_room[:, k][:, None]
            load_kw = bm.sum(load_cw * mask_k, axis=0)

            lb_kw = (
                load_kw + self.available_slots_per_week - 1
            ) // self.available_slots_per_week

            r1.append(int(bm.max(lb_kw)))

        self.r1 = r1
        return r1

    def step2_conflict_lb(self):
        """
        Compute lower bound based on resource conflicts.

        Idea:
            - Aggregate load per class and per teacher
            - Enforce no-overlap constraints
            - Compute required parallel rooms

        Returns:
            List[int]:
                Lower bound per room type.
        """

        weeks_idx = bm.arange(self.weeks)

        active = (
            (self.start_week[:, None] <= weeks_idx)
            & (weeks_idx <= self.end_week[:, None])
        )

        r2 = []

        for k in range(self.room_types):

            mask_k = self.course_room[:, k][:, None]
            active_k = active * mask_k
            load_kw = active_k * self.course_duration[:, None]

            load_wk = load_kw.T

            class_load = load_wk @ self.course_class
            teacher_load = load_wk @ self.course_teacher

            class_lb = (
                class_load + self.available_slots_per_week - 1
            ) // self.available_slots_per_week

            teacher_lb = (
                teacher_load + self.available_slots_per_week - 1
            ) // self.available_slots_per_week

            lb_k = bm.maximum(
                bm.max(class_lb),
                bm.max(teacher_lb)
            )

            r2.append(int(lb_k))

        self.r2 = r2
        return r2

    def step3_constructive(self):
        """
        Perform constructive feasibility check.

        Idea:
            - Try to schedule courses with increasing room count
            - Use greedy placement
            - Ensure no class/teacher conflict

        Returns:
            Tensor:
                Refined lower bound.
        """

        R_con = self.R_lb.copy()

        for k in range(self.room_types):

            courses_k = [
                i for i in range(self.num_courses)
                if self.course_room[i, k] == 1
            ]

            courses_k = sorted(
                courses_k,
                key=lambda i: (
                    -int(self.course_duration[i]),
                    -int(bm.sum(self.course_class[i])),
                    -int(bm.sum(self.course_teacher[i]))
                )
            )

            R_try = self.R_lb[k] + 1

            while True:

                schedule = [
                    [(set(), set()) for _ in range(self.slots_per_week)]
                    for _ in range(R_try)
                ]

                success = True

                if self.global_forbidden_time is None:
                    valid_slots = range(self.slots_per_week)
                else:
                    valid_slots = bm.where(self.global_forbidden_time == 0)[0]

                for i in courses_k:
                    placed = False

                    C = set(bm.where(self.course_class[i] == 1)[0])
                    T = set(bm.where(self.course_teacher[i] == 1)[0])
                    d = int(self.course_duration[i])

                    for r in range(R_try):
                        for s in valid_slots:

                            if s + d > self.slots_per_week:
                                continue

                            if self.global_forbidden_time is not None:
                                if bm.any(self.global_forbidden_time[s:s+d] == 1):
                                    continue

                            feasible = True

                            for t in range(s, s + d):
                                used_c, used_t = schedule[r][t]

                                if (not used_c.isdisjoint(C)) or (not used_t.isdisjoint(T)):
                                    feasible = False
                                    break

                            if not feasible:
                                continue
                            
                            for t in range(s, s + d):
                                used_c, used_t = schedule[r][t]
                                used_c.update(C)
                                used_t.update(T)

                            placed = True
                            break

                        if placed:
                            break

                    if not placed:
                        success = False
                        break

                if success:
                    R_con[k] = R_try
                    break

                R_try += 1

        return bm.array(R_con) + 1

    def analyze(self):
        """
        Execute full lower bound estimation pipeline.

        Steps:
            1. Time-window lower bound
            2. Conflict-based lower bound
            3. Constructive refinement

        Returns:
            Tensor:
                Final estimated lower bound for each room type.
        """

        self.step1_time_window_lb()
        self.step2_conflict_lb()

        self.R_lb = [max(a, b) for a, b in zip(self.r1, self.r2)]

        return self.step3_constructive()