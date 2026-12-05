from pathlib import Path  # 处理算法入参、目录定位和结果目录的绝对路径。
import json  # 解析 Spring Boot 透传的 option_json，也读取目录内校历配置。
import shutil  # 重建本次任务输出目录，避免残留文件进入返回结果。
import time
from fealpy.backend import backend_manager as bm  # 提供算法张量后端能力。
from fealpy.opt import opt_alg_options, initialize, HybridCrossoverKangarooEscapeOpt, QuantumParticleSwarmOpt  # 提供优化器参数构造和优化器实现。

from course_data_loader import CourseDataLoader  # 读取算法主课程数据集。
from dataset_builder import DatasetBuilder  # 将课程、教师、教室、周次等数据组装为优化问题。
from school_course_loader import SchoolCourseLoader  # 读取 Spring Boot 传入的 7 类排课输入文件。
from priority_course_builder import PriorityCourseBuilder  # 构建先行排课和实训固定课程约束。
from timetable_config import TimetableConfig  # 保存周数、天数、节次和全局禁排配置。
from timetable_options import TimetableOptions  # 汇总 TimetableV3 所需的完整参数。
from timetable_v3 import TimetableV3  # 执行排课评价、修复和结果导出。
from week_constraint_builder import WeekConstraintBuilder  # 构建课程周次约束。
from repair_engine import RepairEngine

BASE_DIR = Path(__file__).resolve().parent  # 锁定算法目录，保证 FastAPI 子进程和命令行运行使用同一组相对资源。
DEFAULT_COURSE_DATASET = "report_test_dataset.xlsx" #"courses_canonical_debug-1.xlsx"  # 命令行运行或外部未提供可用课程数据集时使用目录内样例数据。
DEFAULT_GLOBAL_FORBIDDEN = [(1, 4), (1, 5), (1, 6), (1, 7)]  # 默认禁排周二下午，对应算法内部 day-slot 坐标。
DEFAULT_WEEKS = 18  # 目录内样例数据对应的默认教学周数。
DEFAULT_DAYS_PER_WEEK = 5  # 每周默认教学天数。
DEFAULT_SLOTS_PER_DAY = 10  # 每天默认可排节次数。
DEFAULT_POPULATION_SIZE = 100  # 优化器默认种群规模。
DEFAULT_MAX_ITERATIONS = 1000  # 优化器默认迭代次数。
CALLER_DEFAULT_WEEKS = 18  # 调用层未配置业务周数时常见的通用默认值。
CALLER_DEFAULT_SLOTS_PER_DAY = 10  # 调用层未配置业务节次数时常见的通用默认值。
DEFAULT_REPORT_DIR = "./report"  # 报告文件输出目录，排课失败明细和约束报告会写入该目录。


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
    source = global_forbidden or DEFAULT_GLOBAL_FORBIDDEN  # 没有外部配置时使用算法默认值。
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


def _prepare_output_dir(path_value):  # 准备本次任务的输出目录。
    """重建算法目录内的输出目录，确保返回文件都来自本次运行。"""
    output_path = Path(path_value).resolve()  # 标准化目录路径，便于做边界校验。
    output_path.relative_to(BASE_DIR)  # 输出目录必须位于算法目录内，否则让异常阻断危险清理。
    if output_path.exists():  # 目录存在时先删除，避免残留文件被识别为本次产物。
        shutil.rmtree(output_path)  # 删除整个输出目录及其内部文件。
    output_path.mkdir(parents=True, exist_ok=True)  # 重建空目录，保证后续导出方法可以直接写入。
    return str(output_path)  # 返回标准化后的目录文本。


def _existing_output_files(result_dir, report_dir):  # 收集本次算法已经生成的文件路径。
    """返回 Spring Boot 后续导入和下载需要识别的输出文件路径。"""
    result_base = Path(result_dir).resolve()  # 标准化课程表结果目录。
    report_base = Path(report_dir).resolve()  # 标准化报告输出目录。
    files = {  # 定义稳定文件键，供 Spring Boot 按键读取关键产物。
        "course_schedule": result_base / "course_schedule.xlsx",  # 教师课表入库使用的课程排课总表。
        "teacher_course_table": result_base / "teacher_course_table.xlsx",  # 教师视角课表文件。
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
    filepath=None,  # 算法主课程数据集路径，缺省时使用目录内默认数据。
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
):  # 函数体返回 FastAPI job 可写入状态文件的结果字典。
    """执行一次排课计算，支持 FastAPI job 调用和命令行直接运行。"""
    option = _normalize_option(option, option_json)  # 统一 option 输入形态。
    calendar_data = _load_calendar(option)  # 读取本次任务使用的校历。
    weeks = _normalize_algorithm_time(weeks, DEFAULT_WEEKS, CALLER_DEFAULT_WEEKS)  # 规整教学周数。
    days_per_week = _normalize_positive_int(days_per_week, DEFAULT_DAYS_PER_WEEK)  # 规整每周教学天数。
    slots_per_day = _normalize_algorithm_time(slots_per_day, DEFAULT_SLOTS_PER_DAY, CALLER_DEFAULT_SLOTS_PER_DAY)  # 规整每天节次数。
    global_forbidden = _normalize_global_forbidden(global_forbidden)  # 规整全局禁排配置。
    course_dataset_path = _resolve_dataset_path(filepath)  # 解析课程主数据集路径。
    output_dir = _prepare_output_dir(_resolve_output_dir(output_dir))  # 重建结果目录并统一转为绝对路径。
    report_dir = _prepare_output_dir(_resolve_output_dir(DEFAULT_REPORT_DIR))  # 重建报告目录并统一转为绝对路径。

    print(  # 打印入参摘要，FastAPI 会把 stdout 写入任务级算法日志。
        f"-----------------------------------\n"
        f"weeks: {weeks}\n"
        f"days_per_week: {days_per_week}\n"
        f"slots_per_day: {slots_per_day}\n"
        f"global_forbidden: {global_forbidden}\n"
        f"filepath: {course_dataset_path}\n"
        f"output_dir: {output_dir}\n"
        f"filepath1: {filepath1}\n"
        f"filepath2: {filepath2}\n"
        f"filepath3: {filepath3}\n"
        f"filepath4: {filepath4}\n"
        f"filepath5: {filepath5}\n"
        f"filepath6: {filepath6}\n"
        f"filepath7: {filepath7}\n"
        f"option: {option}\n"
        f"task_id: {task_id}\n"
        f"-----------------------------------\n"
    )  # 入参日志结束。
    start_time = time.perf_counter()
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

    teacher_task_df = loader.teacher_task_df  # 保存教师任务落实表数据，供 DatasetBuilder 使用。
    semester_task_df = loader.semester_task_df  # 保存教学班任务落实表数据，供 DatasetBuilder 使用。
    class_student_df = loader.class_student_df  # 保存教学班学生构成数据，供 DatasetBuilder 使用。
    priority_courses_df = loader.priority_courses_df  # 保存先行排课数据，供固定课程构建使用。
    distance_df = loader.distance_df  # 保存宿舍距离数据，供教室和距离约束使用。
    room_info_df = loader.room_info_df  # 保存教室数据，供教室容量和类型约束使用。
    class_info_df = loader.class_info_df  # 保存班级数据，供班级维度约束使用。

    course_groups = loader.parse_course_groups()  # 从任务落实表恢复课程组。
    parsed_groups = loader.parse_course_components(course_groups)  # 解析课程组内理论、实践、实验等组成。
    ordered_units = loader.build_ordered_course_units(parsed_groups)  # 构建按课程组顺序排列的课程单元。
    print(f"恢复课程组数量: {len(course_groups)}")  # 输出课程组数量，便于核对输入规模。
    loader.export_courses_canonical_debug(ordered_units)  # 写出课程单元调试文件，便于排查数据恢复结果。

    priority_builder = PriorityCourseBuilder(priority_courses_df, class_info_df)  # 创建先行排课约束构建器。
    fixed_courses, training_blocks = priority_builder.build()  # 构建固定课程和实训块。

    config = TimetableConfig(  # 创建排课时间配置。
        weeks=weeks,  # 教学周数。
        days_per_week=days_per_week,  # 每周教学天数。
        slots_per_day=slots_per_day,  # 每天可排节次数。
        global_forbidden=global_forbidden,  # 全局禁排时间。
    )  # 时间配置创建结束。

    print("读取数据")  # 标记主课程数据读取阶段。
    templates = CourseDataLoader(course_dataset_path).load()  # 读取算法主课程模板数据。
    course_constraints = WeekConstraintBuilder(templates, config).build()  # 构建课程周次约束。
    problem = DatasetBuilder(  # 组装完整优化问题。
        templates,  # 主课程模板。
        config,  # 时间维度配置。
        training_blocks,  # 实训块约束。
        course_constraints=course_constraints,  # 课程周次约束。
        semester_task_df=semester_task_df,  # 教学班任务落实表。
        teacher_task_df=teacher_task_df,  # 教师任务落实表。
        class_info_df=class_info_df,  # 班级信息表。
        class_student_df=class_student_df,  # 教学班学生构成表。
        dormitory_distance_df=distance_df,  # 宿舍距离表。
        room_info_df=room_info_df,  # 教室信息表。
        teacher_task_file=loader.teacher_task_path,  # 教师任务文件路径用于后续结果回填。
    ).build()  # 生成可评价的排课问题。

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

    options = TimetableOptions(  # 汇总排课评价和结果导出所需参数。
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
        w_conflict=100000,  # 硬冲突惩罚权重。
        w_room_capacity_conflict=10,  # 教室容量冲突权重。
        w_teacher_conflict=10,  # 教师冲突权重。
        w_class_conflict=10,  # 班级冲突权重。
        w_forbidden=50,  # 禁排违背权重。
        w_preferred=50,  # 偏好达成权重。
    )  # 参数汇总结束。

    scheduling = TimetableV3(options)  # 创建排课求解器。
    evaluate = lambda candidate: scheduling.evaluate(candidate)  # 将评价函数传给优化器。
    lb, ub = scheduling.get_bounds()  # 获取优化变量上下界。
    x0 = initialize(DEFAULT_POPULATION_SIZE, num_units, ub, lb)  # 初始化优化器种群。
    print("开始排课")  # 标记优化阶段开始。
    optimizer_option = opt_alg_options(x0, evaluate, (lb, ub), DEFAULT_POPULATION_SIZE, MaxIters=DEFAULT_MAX_ITERATIONS)  # 构造优化器配置。
    # optimizer = QuantumParticleSwarmOpt(optimizer_option)  # 创建量子粒子群优化器。
    optimizer = HybridCrossoverKangarooEscapeOpt(optimizer_option)
    optimizer.run()  # 执行优化过程。
    print("fitness:", optimizer.gbest_f)  # 输出最佳适应度。
    print("gbest:", optimizer.gbest)  # 输出最佳个体编码。
    print("Running time:", time.perf_counter() - start_time, "seconds")  # 输出本次排课总耗时。
    if optimizer.gbest_f == 0:  # 适应度为 0 时直接导出排课结果和统计报告。
        scheduling.output_result(optimizer.gbest, out_dir=output_dir)  # 导出课程表、教师课表和班级课表。
        scheduling.export_failure_report([], out_dir=report_dir)  # 生成空失败明细文件，保证 Spring Boot 第 6 步报告入库流程有稳定文件来源。
        scheduling.output_reports(optimizer.gbest, out_dir=report_dir)  # 导出报告目录下的统计报表。
        scheduling.print_result(optimizer.gbest)  # 打印排课结果摘要。
    else:  # 存在约束违背时先执行修复流程。
        print("解不满足所有约束，尝试修复中...")  # 标记修复阶段开始。
        repair = RepairEngine(scheduling)
        repair_result = repair.repair(optimizer.gbest)
        # repair_result = scheduling.repair(optimizer.gbest)  # 生成修复后的 day-slot 方案和失败报告。
        day_s = repair_result["day"]  # 读取修复后的星期分配。
        start_slot_s = repair_result["start_slot"]  # 读取修复后的起始节次分配。
        failure_report = repair_result["failure_report"]  # 读取修复失败明细。
        scheduling.output_result_from_decoded(day_s, start_slot_s, out_dir=output_dir)  # 按修复结果导出课程表。
        scheduling.export_failure_report(failure_report, out_dir=report_dir)  # 导出 repair_failure_report.xlsx。
        scheduling.output_reports_from_decoded(day_s, start_slot_s, repair_result, out_dir=report_dir)  # 按修复结果导出报告文件。

    print("排课完成")  # 标记本次排课结束。
    return {  # 返回 FastAPI job 状态文件需要保存的核心结果。
        "fitness": float(optimizer.gbest_f),  # 返回最佳适应度。
        "result_dir": str(Path(output_dir).resolve()),  # 返回结果目录绝对路径。
        "output_files": _existing_output_files(output_dir, report_dir),  # 返回 Spring Boot 后续导入和下载所需的真实文件路径。
    }  # 结果字典结束。


def main():  # 命令行入口。
    """在算法目录内直接执行脚本时运行一次排课。"""
    run_timetable()  # 使用目录内默认文件和默认参数执行。


if __name__ == "__main__":  # 只有命令行执行本文件时才启动算法。
    main()  # 进入命令行运行流程。
