import re
from src.course_scheduling.fixed_course_template import FixedCourseTemplate
from src.course_scheduling.training_block import TrainingBlock

class PriorityCourseBuilder:

    def __init__(
        self,
        priority_courses_df,
        class_info_df
    ):
        self.priority_courses_df = priority_courses_df
        self.class_info_df = class_info_df

    def build(self):

        fixed_courses = []

        training_blocks = []

        for _, row in self.priority_courses_df.iterrows():

            course_name = str(row["课程名"]).strip()

            if course_name == "工程训练":

                training = self._build_training_block(row)

                if training is not None:
                    training_blocks.append(training)

            else:

                fixed_course = self._build_single_course(row)

                if fixed_course is not None:
                    fixed_courses.append(fixed_course)
        
        return fixed_courses, training_blocks
    
    def _parse_class_names(self, text):

        if text is None:
            return []

        text = str(text)

        items = re.split(
            r"[;,；，\n\r]+",
            text
        )

        return [
            x.strip()
            for x in items
            if x.strip()
        ]
    
    def _build_training_block(self, row):

        college = str(
            row.get("开课学院", "")
        ).strip()

        teacher_name = str(
            row.get("教师名称", "")
        ).strip()

        course_name = str(
            row.get("课程名", "")
        ).strip()

        class_college = str(
            row.get("教学班所在学院", "")
        ).strip()

        raw_time = str(
            row.get("上课时间", "")
        ).strip()

        start_week = int(
            row["排课起始周"]
        )

        end_week = int(
            row["排课结束周"]
        )

        class_names = self._parse_class_names(
            row["教学班组成"]
        )

        return TrainingBlock(
            college=college,
            teacher_name=teacher_name,
            course_name=course_name,
            class_names=class_names,
            class_college=class_college,
            start_week=start_week,
            end_week=end_week,
            raw_time=raw_time
        )
    
    def _build_single_course(self, row):

        day, slot, duration = self._parse_time(
                row["上课时间"]
            )

        college_name = row["教学班所在学院"]

        grade = int(row["教学班组成"])

        matched_classes = self.class_info_df[
            (self.class_info_df["学院"] == college_name)
            &
            (self.class_info_df["年级"] == grade)
        ]

        class_ids = matched_classes["班号"].tolist()

        class_names = matched_classes["班级"].tolist()

        total_students = (
            matched_classes["班级人数"]
            .fillna(0)
            .sum()
        )

        return FixedCourseTemplate(

            course_name=row["课程名"],

            class_ids=class_ids,
            class_names=class_names,

            total_students=int(total_students),

            teacher_name=row["教师名称"],

            start_week=int(float(row["排课起始周"])),
            end_week=int(float(row["排课结束周"])),

            fixed_day=day,
            fixed_slot=slot,

            duration=duration,

            sessions_per_week=1,

            course_type="实践",

            priority=100
        )
    
    def _parse_time(self, time_str):

        weekday_map = {
            "一": 0,
            "二": 1,
            "三": 2,
            "四": 3,
            "五": 4,
            "六": 5,
            "日": 6
        }

        m = re.search(
            r"星期([一二三四五六日])第(\d+)-(\d+)节",
            time_str
        )

        if m is None:
            raise ValueError(f"无法解析上课时间: {time_str}")

        weekday_cn = m.group(1)

        start_slot = int(m.group(2))
        end_slot = int(m.group(3))

        day = weekday_map[weekday_cn]

        fixed_slot = start_slot - 1

        duration = end_slot - start_slot + 1

        return day, fixed_slot, duration
