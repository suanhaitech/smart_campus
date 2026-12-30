from pathlib import Path  # 处理算法入参、目录定位和结果目录的绝对路径。
import json  # 解析 Spring Boot 透传的 option_json，也读取目录内校历配置。
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.course_scheduling.pipeline import build_options, prepare_course_data, solve
from src.course_scheduling.school_course_loader import SchoolCourseLoader


BASE_DIR = Path(__file__).resolve().parent  # 锁定算法目录，保证 FastAPI 子进程和命令行运行使用同一组相对资源。
DEFAULT_COURSE_DATASET = "report_test_dataset.xlsx"  # 旧解验证脚本使用的样例。
DEFAULT_GLOBAL_FORBIDDEN = [(1, 6), (1, 7)]
DEFAULT_WEEKS = 16
DEFAULT_DAYS_PER_WEEK = 5  # 每周默认教学天数。
DEFAULT_SLOTS_PER_DAY = 10  # 每天默认可排节次数。
DEFAULT_POPULATION_SIZE = 100  # 优化器默认种群规模。
DEFAULT_MAX_ITERATIONS = 1000  # 优化器默认迭代次数。
CALLER_DEFAULT_WEEKS = 18  # 调用层未配置业务周数时常见的通用默认值。
CALLER_DEFAULT_SLOTS_PER_DAY = 10  # 调用层未配置业务节次数时常见的通用默认值。


def _resolve_path(path_value, default_filename):  # 将外部传入路径或目录内默认文件解析为绝对路径文本。
    """解析一个业务输入文件路径，外部路径优先，未传入时读取算法目录内文件。"""
    if path_value:  # 外部已经传入文件路径时，优先使用该路径。
        return str(Path(path_value).expanduser().resolve())  # 统一转为绝对路径，避免工作目录变化影响读取。
    return str((BASE_DIR / default_filename).resolve())  # 未传入时使用目录内默认文件，便于命令行调试。


def _resolve_dataset_path(path_value):  # 解析算法主课程数据集路径。
    """解析课程数据集路径，传入文件存在时使用传入值，否则使用目录内默认数据集。"""
    if path_value:  # FastAPI 调用可能传入保留参数 filepath。
        candidate = Path(path_value).expanduser().resolve()  # 将候选数据集路径标准化。
        if candidate.is_file():  # 只有候选文件真实存在时才使用它。
            return str(candidate)  # 返回可被 CourseDataLoader 读取的绝对路径。
    return str((BASE_DIR / DEFAULT_COURSE_DATASET).resolve())  # 候选不可用时使用算法目录内数据集。


def _normalize_option(option=None, option_json=None):  # 统一处理字典形式和 JSON 字符串形式的算法选项。
    """把 option 或 option_json 规整为字典，供校历和策略读取。"""
    if isinstance(option, dict):  # FastAPI job 链路会直接传入字典。
        return option  # 字典可直接使用。
    if isinstance(option_json, str) and option_json.strip():  # 命令行或其他调用方可传 JSON 字符串。
        return json.loads(option_json)  # JSON 字符串解析失败时让异常向上抛出，便于定位入参问题。
    return {}  # 未提供选项时返回空字典，后续会读取目录内校历文件。


def _load_calendar(option):  # 读取排课校历配置。
    """优先读取 option.XTUCalendar，缺省时读取算法目录内 Calendar.json。"""
    calendar = option.get("XTUCalendar") if isinstance(option, dict) else None  # Spring Boot 固化的校历位于 option.XTUCalendar。
    if calendar:  # 已经拿到校历快照时，直接使用该数据。
        return calendar  # 返回本次任务使用的校历内容。
    calendar_path = BASE_DIR / "Calendar.json"  # 命令行调试使用目录内校历文件。
    with calendar_path.open("r", encoding="utf-8") as file:  # 使用 UTF-8 读取中文校历内容。
        return json.load(file)  # 返回 JSON 对象给 SchoolCourseLoader。


def _normalize_global_forbidden(global_forbidden):  # 规整全局禁排时间格式。
    """把外部传入的 day-slot 列表规整为 tuple 列表，缺省时使用默认禁排。"""
    source = DEFAULT_GLOBAL_FORBIDDEN if global_forbidden is None else global_forbidden  # 没有外部配置时使用算法默认值。
    return [tuple(item) for item in source]  # TimetableConfig 需要可迭代的 day-slot 二元组。


def _normalize_positive_int(value, default_value):  # 规整正整数配置。
    """把外部数值转为正整数，空值时使用默认值。"""
    if value is None:  # 调用方没有给值时使用默认值。
        return default_value  # 返回当前算法目录使用的默认配置。
    normalized = int(value)  # 将字符串或数字统一转为 int。
    if normalized <= 0:  # 周数、天数和节次数不能小于等于 0。
        raise ValueError("排课时间维度必须大于 0")  # 抛出明确业务错误，供 FastAPI job 写入失败原因。
    return normalized  # 返回可用于 TimetableConfig 的正整数。


def _normalize_algorithm_time(value, default_value, caller_default_value):  # 规整算法时间维度。
    """调用层只携带通用默认值时，继续使用当前目录数据匹配的业务默认值。"""
    if value is None or int(value) == caller_default_value:  # 空值或通用默认值都不代表用户已经确认业务时间维度。
        return default_value  # 返回当前目录数据匹配的业务默认值。
    return _normalize_positive_int(value, default_value)  # 用户显式传入其他正整数时按传入值执行。


def _resolve_output_dir(path_value):  # 解析结果或报告输出目录。
    """把相对输出目录固定到算法目录下，把绝对输出目录标准化。"""
    output_path = Path(path_value)  # 将传入目录转为 Path，便于判断是否绝对路径。
    if output_path.is_absolute():  # 调用方传入绝对目录时不改变业务位置。
        return str(output_path.resolve())  # 返回标准化后的绝对目录。
    return str((BASE_DIR / output_path).resolve())  # 相对目录固定在算法目录下，避免工作目录变化导致文件分散。


def _existing_output_files(result_dir, report_dir):  # 收集本次算法已经生成的文件路径。
    """返回 Spring Boot 后续导入和下载需要识别的输出文件路径。"""
    result_base = Path(result_dir).resolve()  # 标准化课程表结果目录。
    report_base = Path(report_dir).resolve()  # 标准化报告输出目录。
    files = {  # 定义稳定文件键，供 Spring Boot 按键读取关键产物。
        "course_schedule": result_base / "course_schedule.xlsx",  # 教师课表入库使用的课程排课总表。
        "teacher_course_table": result_base / "teacher_course_table.xlsx",  # 教师视角课表文件。
        "teacher_course_json": result_base / "teacher_course_table.json",
        "class_course_table": result_base / "class_course_table.xlsx",  # 班级视角课表文件。
        "teacher_task_backfill": result_base / "教师任务落实_排课回填.xlsx",  # 教师任务落实回填文件。
        "repair_failure_report": report_base / "repair_failure_report.xlsx",  # 第 6 步分页报告入库使用的失败明细。
        "soft_constraint_report": report_base / "soft_constraint_report.xlsx",  # 软约束达成度报告。
        "hard_constraint_report": report_base / "hard_constraint_report.xlsx",  # 硬约束冲突报告。
    }  # 文件键定义结束。
    return {name: str(path) for name, path in files.items() if path.exists()}  # 只返回真实存在的文件，避免 Spring Boot 读取不存在路径。


def run_timetable(  # 暴露给 FastAPI SchedulerRunner 的函数入口。
    weeks=DEFAULT_WEEKS,  # 教学周数，FastAPI 可覆盖。
    days_per_week=DEFAULT_DAYS_PER_WEEK,  # 每周教学天数，FastAPI 可覆盖。
    slots_per_day=DEFAULT_SLOTS_PER_DAY,  # 每天节次数，FastAPI 可覆盖。
    global_forbidden=None,  # 全局禁排 day-slot 列表。
    filepath=None,  # 可选课程数据集路径，留空时从本次任务的业务表生成。
    output_dir="./results",  # 课程表结果输出目录。
    filepath1=None,  # 教学班学生构成 CSV 或 Excel 路径。
    filepath2=None,  # 宿舍区到教学区距离表路径。
    filepath3=None,  # 先行排课课表路径。
    filepath4=None,  # 教师任务落实表路径。
    filepath5=None,  # 教学班任务落实表路径。
    filepath6=None,  # 教室信息表路径。
    filepath7=None,  # 班级信息表路径。
    option=None,  # Spring Boot 固化的策略和校历选项。
    option_json=None,  # JSON 字符串形式的策略和校历选项。
    task_id=None,  # Spring Boot 排课任务 ID，用于日志追踪。
    population_size=DEFAULT_POPULATION_SIZE,
    max_iterations=DEFAULT_MAX_ITERATIONS,
    include_preferences=False,
):  # 函数体返回 FastAPI job 可写入状态文件的结果字典。
    """执行排课并返回优化器适应度和修复后的文件路径。"""
    option = _normalize_option(option, option_json)  # 统一 option 输入形态。
    calendar_data = _load_calendar(option)  # 读取本次任务使用的校历。
    weeks = _normalize_positive_int(weeks, DEFAULT_WEEKS)  # 规整教学周数。
    days_per_week = _normalize_positive_int(days_per_week, DEFAULT_DAYS_PER_WEEK)  # 规整每周教学天数。
    slots_per_day = _normalize_algorithm_time(slots_per_day, DEFAULT_SLOTS_PER_DAY, CALLER_DEFAULT_SLOTS_PER_DAY)  # 规整每天节次数。
    global_forbidden = _normalize_global_forbidden(global_forbidden)  # 规整全局禁排配置。
    output_dir = Path(_resolve_output_dir(output_dir))
    report_dir = output_dir / "report"
    print(f"排课任务 {task_id}，教学周数 {weeks}")
    loader = SchoolCourseLoader(  # 创建综合业务数据读取器。
        teacher_task_path=_resolve_path(filepath4, "教师任务落实.xlsx"),  # 教师任务落实表来自 filepath4。
        semester_task_path=_resolve_path(filepath5, "学期任务落实.xlsx"),  # 教学班任务落实表来自 filepath5。
        class_student_map_path=_resolve_path(filepath1, "教学班学生构成情况中间表2.csv"),  # 教学班学生构成数据来自 filepath1。
        priority_courses_path=_resolve_path(filepath3, "先行排课课程.xlsx"),  # 先行排课数据来自 filepath3。
        dormitory_distance_path=_resolve_path(filepath2, "宿舍区到教学区距离表.xlsx"),  # 宿舍距离数据来自 filepath2。
        room_info_path=_resolve_path(filepath6, "教室信息表.xlsx"),  # 教室信息来自 filepath6。
        class_info_path=_resolve_path(filepath7, "班级信息表.xlsx"),  # 班级信息来自 filepath7。
        calendar_data=calendar_data,  # 校历来自 option 或目录内配置。
    )  # 读取器创建结束。
    loader.load()  # 读取全部业务输入表。

    data = prepare_course_data(
        loader,
        dataset_path=filepath,
        weeks=weeks,
        include_preferences=include_preferences,
        days_per_week=days_per_week,
        slots_per_day=slots_per_day,
        global_forbidden=global_forbidden,
    )
    solution, fitness, scheduling = solve(build_options(data), population_size, max_iterations)
    scheduling.output_result(solution, out_dir=output_dir, write_json=True)

    print("排课完成")  # 标记本次排课结束。
    return {  # 返回 FastAPI job 状态文件需要保存的核心结果。
        "fitness": float(fitness),  # 返回最佳适应度。
        "result_dir": str(Path(output_dir).resolve()),  # 返回结果目录绝对路径。
        "output_files": _existing_output_files(output_dir, report_dir),  # 返回 Spring Boot 后续导入和下载所需的真实文件路径。
    }  # 结果字典结束。


def main():  # 命令行入口。
    """在算法目录内直接执行脚本时运行一次排课。"""
    run_timetable()  # 使用目录内默认文件和默认参数执行。


if __name__ == "__main__":  # 只有命令行执行本文件时才启动算法。
    main()  # 进入命令行运行流程。
