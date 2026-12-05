import pandas as pd

from fealpy.backend import backend_manager as bm
from fealpy.opt import opt_alg_options, initialize, HybridCrossoverKangarooEscapeOpt, QuantumParticleSwarmOpt
from timetable import Timetable
from timetable_v3 import TimetableV3
from excel_course_loader import ExcelCourseLoader
from dataset_builder import DatasetBuilder
from timetable_options import TimetableOptions
from timetable_config import TimetableConfig
from course_data_loader import CourseDataLoader
from week_constraint_builder import WeekConstraintBuilder
from school_course_loader import SchoolCourseLoader
from priority_course_builder import PriorityCourseBuilder
from collections import defaultdict
import json
from pathlib import Path

calendar_path = Path(__file__).resolve().parent / "Calendar.json"

with open(calendar_path, "r", encoding="utf-8") as f:
    calendar_data = json.load(f)

BASE_DIR = Path(__file__).resolve().parent

loader = SchoolCourseLoader(
    teacher_task_path=BASE_DIR / "教师任务落实.xlsx",
    semester_task_path=BASE_DIR / "学期任务落实.xlsx",
    class_student_map_path=BASE_DIR / "教学班学生构成情况中间表2.csv",
    priority_courses_path=BASE_DIR / "先行排课课程.xlsx",
    dormitory_distance_path=BASE_DIR / "宿舍区到教学区距离表.xlsx",
    room_info_path=BASE_DIR / "教室信息表.xlsx",
    class_info_path=BASE_DIR / "班级信息表.xlsx",
    calendar_data=calendar_data
)
loader.load()

teacher_task_df = loader.teacher_task_df
semester_task_df = loader.semester_task_df
class_student_df = loader.class_student_df
priority_courses_df = loader.priority_courses_df
distance_df = loader.distance_df
room_info_df = loader.room_info_df
class_info_df = loader.class_info_df
calendar = loader.calendar_data

course_groups = loader.parse_course_groups()

parsed_groups = loader.parse_course_components(course_groups)

ordered_units = loader.build_ordered_course_units(
    parsed_groups
)
print(f"恢复课程组数量: {len(course_groups)}")

loader.export_courses_canonical_debug(
    ordered_units
)

priority_builder = PriorityCourseBuilder(
    priority_courses_df,
    class_info_df
)
fixed_courses, training_blocks = \
    priority_builder.build()

weeks = 18         # 最大周数
days_per_week = 5  # 每周天数
slots_per_day = 10 # 每天时段数
global_forbidden = [
    (1,6),(1,7)  # 周二下午(1,4),(1,5),
]

config = TimetableConfig(
    weeks=weeks,
    days_per_week=days_per_week,
    slots_per_day=slots_per_day,
    global_forbidden=global_forbidden
)

# 读取数据
print("读取数据")
# filepath = "courses.xlsx"
# filepath = "report_test_dataset.xlsx"
filepath = "courses_canonical_debug-1.xlsx"
# filepath = "mech_auto_1_debug.xlsx"
# filepath = "target_sessions_debug.xlsx"
# templates = ExcelCourseLoader(filepath).load()
templates = CourseDataLoader(filepath).load()

course_constraints = WeekConstraintBuilder(templates, config).build()

problem = DatasetBuilder(
    templates, 
    config,
    training_blocks,
    course_constraints=course_constraints,
    semester_task_df=loader.semester_task_df,
    teacher_task_df=loader.teacher_task_df,
    class_info_df=loader.class_info_df,
    class_student_df=loader.class_student_df,
    dormitory_distance_df=loader.distance_df,
    room_info_df=loader.room_info_df, 
    teacher_task_file=loader.teacher_task_path
).build()

# ---------- block-level ----------
start_week = problem.unit_start_week - 1 # 开始周
end_week = problem.unit_end_week - 1 # 结束周
room_metadata = problem.room_metadata
unit_class = problem.unit_class # 课程班级关系
spw = problem.unit_sessions_per_week
unit_duration = bm.array([
    d[0] for d in problem.unit_session_durations
])

num_units = problem.n_course
num_classes = unit_class.shape[1] # 班级数量
num_teachers = problem.unit_teacher.shape[1] # 教师数量
num_rooms = problem.num_rooms # 教室数量

# ---------- session-level ----------
session_of_block = problem.session_of_block

session_teacher = problem.session_teacher
session_class   = problem.session_class
session_rooms   = problem.session_rooms

session_start_week = problem.session_start_week - 1
session_end_week   = problem.session_end_week - 1

session_duration = problem.session_duration

session_spw = problem.session_spw
session_order = problem.session_order
session_has_order = problem.session_has_order
session_types = problem.session_types

session_repeat_group=problem.session_repeat_group
session_repeat_index=problem.session_repeat_index
session_repeat_count=problem.session_repeat_count
session_student_count=problem.session_student_count
session_blocked_week_mask=problem.session_blocked_week_mask
# course_teacher = problem.course_teacher # 课程教师关系
# course_room = problem.course_room # 课程教室类型关系

forbidden_time = problem.forbidden_time
preferred_time = problem.preferred_time
global_forbidden_time = problem.global_forbidden_time

print(num_units)
print(session_of_block.shape)

print("教室数量：", num_rooms)

# 定义冲突系数
w_conflict = 100000
w_room_capacity_conflict = 10  # 教室冲突
w_teacher_conflict = 10  # 教师冲突
w_class_conflict = 10  # 班级冲突
w_forbidden = 50
w_preferred = 50

options = TimetableOptions(
    templates=templates,

    # ---------- block ----------
    start_week=start_week,
    end_week=end_week,

    weeks=weeks,
    days_per_week=days_per_week,
    slots_per_day=slots_per_day,

    num_classes=num_classes,
    num_teachers=num_teachers,
    num_rooms=num_rooms,
    room_metadata=room_metadata,
    unit_class=unit_class,
    unit_duration=unit_duration,
    problem=problem,

    # ---------- session ----------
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
    session_repeat_group=session_repeat_group,
    session_repeat_index=session_repeat_index,
    session_repeat_count=session_repeat_count,
    session_student_count=session_student_count,
    session_blocked_week_mask=session_blocked_week_mask,
    fixed_courses=fixed_courses,

    # ---------- 其他 ----------
    spw=spw,

    forbidden_time=forbidden_time,
    preferred_time=preferred_time,
    global_forbidden_time=global_forbidden_time,

    w_conflict=w_conflict,
    w_room_capacity_conflict=w_room_capacity_conflict,
    w_teacher_conflict=w_teacher_conflict,
    w_class_conflict=w_class_conflict,
    w_forbidden=w_forbidden,
    w_preferred=w_preferred
)

scheduling = TimetableV3(options)


# 从 Excel 中读取已有排课解
# time_value 列表示每门课对应的时间编码变量
df = pd.read_excel("gbest.xlsx")
x = df["time_value"].values

from repair_engine import RepairEngine

# 如有需要，可以先打印当前课表
# scheduling.print_result(x) 
# scheduling.output_result(x)
# 对已有解进行修复：
# 1. 将 x 解码为 day 和 start_slot
# 2. 检测教师/班级/教室/全局禁排等冲突
# 3. 对冲突课程做局部调整

repair = RepairEngine(scheduling)

repair_result = repair.repair(x)

# repair_result = scheduling.repair(x)

day_s = repair_result["day"]

start_slot_s = repair_result["start_slot"]

failure_report = repair_result["failure_report"]

scheduling.output_result_from_decoded(day_s, start_slot_s)

scheduling.export_failure_report(failure_report)

scheduling.output_reports_from_decoded(day_s, start_slot_s, repair_result)