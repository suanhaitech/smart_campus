import os
import pandas as pd

from fealpy.backend import backend_manager as bm


class Timetable:
    """
    Timetable optimization problem for course scheduling.

    This class defines:
        - Encoding / decoding between continuous decision variables
          and discrete timetable assignments (day, slot, room)
        - Constraint evaluation via weighted conflict penalties
        - Result visualization and export utilities

    The class is solver-agnostic and can be used with any population-based
    or continuous optimizer that operates on variables in [0, 1].
    """

    def __init__(self, options):
        """
        Initialize the timetable problem from a TimetableOptions object.

        Parameters:
            options (TimetableOptions):
                Structured configuration and dataset required
                for timetable optimization.
        """
        self.options = options

        # ----------------------------
        # Course-level attributes
        # ----------------------------
        self.course_id = options.course_id
        self.start_week = options.start_week
        self.end_week = options.end_week

        self.course_class = options.course_class
        self.course_teacher = options.course_teacher
        self.course_duration = options.course_duration
        self.course_room = options.course_room

        self.forbidden_time = options.forbidden_time
        self.preferred_time = options.preferred_time

        self.num_courses = self.course_id.shape[0]

        # ----------------------------
        # Global configuration
        # ----------------------------
        self.num_classes = options.num_classes
        self.num_teachers = options.num_teachers
        self.num_rooms = options.num_rooms
        self.num_room_types = self.num_rooms.shape[0]

        self.weeks = options.weeks
        self.days_per_week = options.days_per_week
        self.slots_per_day = options.slots_per_day

        # ----------------------------
        # Penalty weights
        # ----------------------------
        self.w_conflict = options.w_conflict
        self.w_room_conflict = options.w_room_conflict
        self.w_teacher_conflict = options.w_teacher_conflict
        self.w_class_conflict = options.w_class_conflict
        self.w_forbidden = options.w_forbidden
        self.w_preferred = options.w_preferred

        # ----------------------------
        # Pairwise masks and relations
        # ----------------------------

        # Upper-triangular mask to count each course pair only once
        idx = bm.arange(self.num_courses)
        self.upper_triangle_mask = idx[:, None] < idx[None, :]

        # Course active-week overlap matrix
        sw_i = self.start_week[:, None]
        sw_j = self.start_week[None, :]
        ew_i = self.end_week[:, None]
        ew_j = self.end_week[None, :]

        self.overlap_mat = ~(
            (ew_i < sw_j) |
            (ew_j < sw_i)
        )

        # Shared-teacher indicator matrix
        self.same_teacher_mat = (self.course_teacher @ self.course_teacher.T) > 0

        # Shared-class indicator matrix
        self.same_class_mat = (self.course_class @ self.course_class.T) > 0

        # Same room-type indicator matrix
        self.same_room_type_mat = (
            self.course_room[:, None] == self.course_room[None, :]
        )

    # ------------------------------------------------------------------
    # Encoding / decoding utilities
    # ------------------------------------------------------------------

    def get_bounds(self):
        """
        Return variable bounds for the optimizer.

        All decision variables are assumed to lie in [0, 1].

        Returns:
            tuple: (lower_bound, upper_bound)
        """
        return 0, 1

    def allowed_start_slots(self, duration: int):
        """
        Return valid starting slots for a given course duration.

        This enforces institutional or pedagogical constraints on
        allowable start times.

        Parameters:
            duration (int): Course duration in slots

        Returns:
            Tensor: Allowed starting slot indices
        """
        if duration == 1:
            return bm.array([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10], dtype=bm.int32)
        elif duration == 2:
            return bm.array([0, 2, 4, 6, 8], dtype=bm.int32)
        elif duration == 3:
            return bm.array([0, 1, 4, 5, 8], dtype=bm.int32)
        elif duration == 4:
            return bm.array([0, 4], dtype=bm.int32)
        else:
            raise ValueError("Unsupported course duration")

    def decode_start_slot(self, x, duration):
        """
        Decode a continuous variable into a valid starting slot.

        Parameters:
            x (Tensor): Continuous variable in [0,1]
            duration (int): Course duration

        Returns:
            Tensor: Discrete starting slot index
        """
        allowed = self.allowed_start_slots(int(duration))
        k = allowed.shape[0]

        idx = bm.minimum(
            bm.astype(bm.floor(x * k), bm.int32),
            k - 1
        )

        return allowed[idx]

    def decode_room(self, x_room):
        """
        Decode room assignment variables into discrete room IDs.

        Room indices are resolved separately for each room type.

        Parameters:
            x_room (Tensor): Continuous room variables, shape (pop, C)

        Returns:
            Tensor: Discrete room indices, shape (pop, C)
        """
        room_id = bm.zeros_like(x_room, dtype=bm.int32)

        for k in range(self.num_room_types):
            mask = (self.course_room == k)
            n_k = self.num_rooms[k]

            if n_k > 0:
                r = bm.astype(bm.floor(x_room[:, mask] * n_k), bm.int32)
                r = bm.clip(r, 0, n_k - 1)
                room_id[:, mask] = r

        return room_id

    def decode_day(self, x_day):
        """
        Decode continuous variables into day indices.

        Parameters:
            x_day (Tensor): Continuous day variables

        Returns:
            Tensor: Discrete day indices
        """
        day = bm.astype(bm.floor(x_day * self.days_per_week), bm.int32)
        return bm.clip(day, 0, self.days_per_week - 1)

    def decode_slot(self, x_slot):
        """
        Decode continuous variables into starting slots for all courses.

        Parameters:
            x_slot (Tensor): Continuous slot variables

        Returns:
            Tensor: Discrete starting slots
        """
        pop = x_slot.shape[0]
        slot = bm.zeros((pop, self.num_courses), dtype=bm.int32)

        for i in range(self.num_courses):
            duration = self.course_duration[i]
            slot[:, i] = self.decode_start_slot(x_slot[:, i], duration)

        return slot

    def decode(self, x):
        """
        Decode a population of decision vectors into timetable assignments.

        Parameters:
            x (Tensor): Population decision matrix, shape (pop, 3*C)

        Returns:
            tuple: (room, day, slot)
        """
        pop = x.shape[0]
        x = bm.reshape(x, (pop, 3, self.num_courses))

        day = self.decode_day(x[:, 0])
        slot = self.decode_slot(x[:, 1])
        room = self.decode_room(x[:, 2])

        return room, day, slot

    # ------------------------------------------------------------------
    # Objective evaluation
    # ------------------------------------------------------------------

    def evaluate(self, pop_x):
        """
        Evaluate timetable solutions via weighted conflict penalties.

        Parameters:
            pop_x (Tensor): Population decision matrix

        Returns:
            Tensor: Fitness values (lower is better)
        """
        conflict = self._conflict_penalty(pop_x)

        preference = self.preferred_forbidden(pop_x)

        return (
            self.w_conflict * conflict + 
            preference
        )
        
    def _conflict_penalty(self, pop_x):
        """
        Compute structural conflict penalties for a population of schedules.

        Conflict types considered:
            1. Room conflicts:
            Two courses assigned to the same physical room at overlapping time.
            2. Teacher conflicts:
            Two courses sharing at least one teacher at overlapping time.
            3. Class conflicts:
            Two courses sharing at least one class at overlapping time.

        Time overlap condition:
            Two sessions overlap if:
                - They occur on the same day, AND
                - Their time intervals intersect considering course duration.

        Pairwise conflicts are counted once using an upper-triangular mask.

        Parameters:
            pop_x (Tensor): Decision variables, shape (pop, 3*C)

        Returns:
            Tensor: Weighted conflict penalty per individual, shape (pop,)
        """
        room, day, slot = self.decode(pop_x)

        # Time overlap considering duration
        end = slot + self.course_duration[None, :]
        s_i = slot[:, :, None]
        s_j = slot[:, None, :]
        e_i = end[:, :, None]
        e_j = end[:, None, :]

        time_overlap = ~((e_i <= s_j) | (e_j <= s_i))
        same_day = day[:, :, None] == day[:, None, :]
        same_time = same_day & time_overlap

        overlap = self.overlap_mat[None, :, :]
        upper = self.upper_triangle_mask[None, :, :]

        # Room conflicts
        same_room_type = self.same_room_type_mat[None, :, :]
        same_room_id = room[:, :, None] == room[:, None, :]
        room_conflict = bm.sum(
            overlap & same_time & same_room_type & same_room_id & upper,
            axis=(1, 2)
        )

        # Teacher conflicts
        teacher_conflict = bm.sum(
            overlap & same_time & self.same_teacher_mat[None, :, :] & upper,
            axis=(1, 2)
        )

        # Class conflicts
        class_conflict = bm.sum(
            overlap & same_time & self.same_class_mat[None, :, :] & upper,
            axis=(1, 2)
        )

        return (
            self.w_room_conflict * room_conflict +
            self.w_teacher_conflict * teacher_conflict +
            self.w_class_conflict * class_conflict
        )  
    
    def preferred_forbidden(self, pop_x):
        """
        Compute soft-constraint penalties related to time preferences.

        This method evaluates:

            1. Forbidden violations:
            A course scheduled at any forbidden time slot incurs a penalty.

            2. Preferred violations:
            If a course defines preferred time slots but is not scheduled
            in any of them, a penalty is incurred.

        Preference model semantics:
            - Forbidden constraints are hard-negative preferences.
            - Preferred constraints are soft-positive preferences.
            - Courses without defined preferences are ignored.

        Parameters:
            pop_x (Tensor): Decision variables, shape (pop, 3*C)

        Returns:
            Tensor: Weighted preference penalty per individual.
        """

        _, day, slot = self.decode(pop_x)

        pop = day.shape[0]
        C = self.num_courses
        D = self.days_per_week
        S = self.slots_per_day
        T = D * S

        # --------------------------------------------------
        # Compute flattened time index
        # --------------------------------------------------

        time_index = day * S + slot   # (pop, C)

        # ----------------------------------------
        # Forbidden violations
        # ----------------------------------------

        forbidden_hit = self.forbidden_time[None, :, :]  # (1,C,T)

        time_range = bm.arange(T)[None, None, :]         # (1,1,T)

        time_oh = bm.astype(
            time_index[:, :, None] == time_range,
            bm.int32
        )                                                # (pop,C,T)

        forbidden_violation = bm.sum(
            time_oh * forbidden_hit,
            axis=(1, 2)
        )

        # ----------------------------------------
        # Preferred violations
        # ----------------------------------------

        pref_hit = self.preferred_time[None, :, :]  # (1,C,T)

        has_pref = bm.sum(self.preferred_time, axis=1) > 0  # (C,)
        has_pref = has_pref[None, :]                        # (1,C)

        satisfied_pref = bm.sum(
            time_oh * pref_hit,
            axis=2
        ) > 0                                               # (pop,C)

        pref_violation = has_pref & (~satisfied_pref)

        preferred_violation = bm.sum(
            bm.astype(pref_violation, bm.int32),
            axis=1
        )

        # --------------------------------------------------
        # Weighted aggregation
        # --------------------------------------------------

        return (
            self.w_forbidden * forbidden_violation +
            self.w_preferred * preferred_violation
        )
    
    def print_result(self, g_best, save: bool = False, out_dir: str = "./results"):
        """
        Display and optionally export the best timetable solution.

        Parameters:
            g_best (Tensor): Best decision vector found by optimizer.
            save (bool): Whether to export results to Excel.
            out_dir (str): Directory where result files are written.

        Output:
            - Console-readable schedule
            - Optional Excel files (course / teacher / class views)
        """
        room, day, slot = self.decode(g_best[None, :])
        room = room[0]
        day  = day[0]
        slot = slot[0]
        
        print("\n====== 排课结果 ======\n")

        for i in range(self.num_courses):

            classes  = bm.where(self.course_class[i] > 0)[0]
            teachers = bm.where(self.course_teacher[i] > 0)[0]

            class_str = ", ".join([f"{c+1}" for c in classes])
            teacher_str = ", ".join([f"{t+1}" for t in teachers])

            start_slot = slot[i] + 1
            end_slot = slot[i] + self.course_duration[i]
            
            print(
                f"课程 {i+1:02d} | "
                f"班级 [{class_str}] | "
                f"教师 [{teacher_str}] | "
                f"{self.course_room[i]} 类教室 {room[i]+1} | "
                f"时间：第 {self.start_week[i]+1} 周 到 第 {self.end_week[i]+1} 周，"
                f"每周 星期 {day[i]+1} 第 {start_slot}–{end_slot} 节"
            )

        if save:
            self._export_course_table_excel(room, day, slot, out_dir)
            self._export_teacher_table_excel(room, day, slot, out_dir)
            self._export_class_table_excel(room, day, slot, out_dir)
       
    def _export_teacher_table_excel(self, room, day, slot, out_dir):
        """
        Export teacher-centric timetable view to Excel.

        Each row represents:
            (teacher, course, class set, room, week range, day, time interval)

        The output is sorted by:
            - Teacher ID
            - Course ID

        File:
            teacher_course_table.xlsx
        """
        os.makedirs(out_dir, exist_ok=True)

        rows = []

        num_teachers = self.course_teacher.shape[1]

        for t in range(num_teachers):
            course_ids = bm.where(self.course_teacher[:, t] > 0)[0]

            for i in course_ids:
                class_ids = bm.where(self.course_class[i] > 0)[0]

                rows.append({
                    "teachers": t + 1,
                    "course_id": i + 1,
                    "class": ", ".join(str(c + 1) for c in class_ids),
                    "room": room[i] + 1,
                    "start_week": int(self.start_week[i]) + 1,
                    "end_week": int(self.end_week[i]) + 1,
                    "day": int(day[i] + 1),
                    "start_slot": int(slot[i] + 1),
                    "end_slot": int(slot[i] + self.course_duration[i]),
                })

        df = pd.DataFrame(rows)

        df = df.sort_values(by=["teachers", "course_id"])

        path = os.path.join(out_dir, "teacher_course_table.xlsx")
        df.to_excel(path, index=False)

        print(f"教师课程表已保存到：{path}\n")

    def _export_class_table_excel(self, room, day, slot, out_dir):
        """
        Export class-centric timetable view to Excel.

        Each row represents:
            (class, course, teacher set, room, week range, day, time interval)

        The output is sorted by:
            - Class ID
            - Course ID

        File:
            class_course_table.xlsx
        """
        os.makedirs(out_dir, exist_ok=True)

        rows = []

        num_classes = self.course_class.shape[1]

        for c in range(num_classes):
            course_ids = bm.where(self.course_class[:, c] > 0)[0]

            for i in course_ids:
                teacher_ids = bm.where(self.course_teacher[i] > 0)[0]

                rows.append({
                    "class": c + 1,
                    "course_id": i + 1,
                    "teachers": ", ".join(str(t + 1) for t in teacher_ids),
                    "room": room[i] + 1,
                    "start_week": int(self.start_week[i]) + 1,
                    "end_week": int(self.end_week[i]) + 1,
                    "day": int(day[i] + 1),
                    "start_slot": int(slot[i] + 1),
                    'end_slot': int(slot[i] + self.course_duration[i]),
                })

        df = pd.DataFrame(rows)

        df = df.sort_values(by=["class", "course_id"])

        path = os.path.join(out_dir, "class_course_table.xlsx")
        df.to_excel(path, index=False)

        print(f"班级课程表已保存到：{path}\n")

    def _export_course_table_excel(self, room, day, slot, out_dir):
        """
        Export course-centric timetable view to Excel.

        Each row corresponds to one course and its assigned:

            - Class set
            - Teacher set
            - Room
            - Active week range
            - Scheduled day and time interval

        File:
            course_schedule.xlsx
        """
        os.makedirs(out_dir, exist_ok=True)

        rows = []

        for i in range(self.num_courses):
            classes  = bm.where(self.course_class[i] > 0)[0]
            teachers = bm.where(self.course_teacher[i] > 0)[0]

            rows.append({
                "course_id": i + 1,
                "classes": ", ".join(str(int(c + 1)) for c in classes),
                "teachers": ", ".join(str(int(t + 1)) for t in teachers),
                "room": int(room[i] + 1),
                "start_week": int(self.start_week[i] + 1),
                "end_week": int(self.end_week[i] + 1),
                "day": int(day[i] + 1),
                "start_slot": int(slot[i] + 1),
                "end_slot": int(slot[i] + self.course_duration[i]),
            })

        df = pd.DataFrame(rows)

        path = os.path.join(out_dir, "course_schedule.xlsx")
        df.to_excel(path, index=False)

        print(f"\n课表已保存到：{path}\n")