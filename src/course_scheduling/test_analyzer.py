from fealpy.backend import backend_manager as bm
from fealpy.opt import opt_alg_options, initialize, HybridCrossoverKangarooEscapeOpt, QuantumParticleSwarmOpt
from timetable import Timetable
from timetable_v2 import TimetableV2
from excel_course_loader import ExcelCourseLoader
from dataset_builder import DatasetBuilder
from timetable_options import TimetableOptions
from timetable_config import TimetableConfig
from course_unit_builder import CourseUnitBuilder
from unit_tensor_builder import UnitTensorBuilder

weeks = 20         # 最大周数
days_per_week = 5  # 每周天数
slots_per_day = 11 # 每天时段数
global_forbidden = [
    (1,4),(1,5),(1,6),(1,7)  # 周二下午
]

config = TimetableConfig(
    weeks=weeks,
    days_per_week=days_per_week,
    slots_per_day=slots_per_day,
    global_forbidden=global_forbidden
)

# 读取数据
print("读取数据")
filepath = "courses.xlsx"
templates = ExcelCourseLoader(filepath).load()

problem = DatasetBuilder(templates, config).build()