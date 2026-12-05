from dataclasses import dataclass
from typing import List

@dataclass
class TrainingBlock:

    college: str

    teacher_name: str

    course_name: str

    class_names: List[str]

    class_college: str

    start_week: int      # 学校周

    end_week: int        # 学校周

    raw_time: str = ""

    @property
    def class_set(self):

        return set(self.class_names)

    @property
    def teaching_start_week(self):

        return self.start_week - 1

    @property
    def teaching_end_week(self):

        return self.end_week - 1