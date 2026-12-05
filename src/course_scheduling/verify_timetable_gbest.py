# -*- coding: utf-8 -*-
"""
独立校验脚本：读取 timetable_example.py 的运行日志，解析 gbest，
按相同的数据加载与问题构建流程重建排课问题，独立复核：
    1) evaluate(gbest) 的 fitness 是否与日志一致（复现性）；
    2) 全局禁排时段是否有命中（独立逐时段检查）；
    3) 教师、班级在同一时段是否有重叠（独立逐周展开检查）；
    4) 随机初始种群的 fitness 对照（优化前基线）；
并将 gbest 解码后的逐 session 课表导出为 CSV。

用法（在 fastApi/algorithm 目录下）：
    python verify_timetable_gbest.py [运行日志路径]
"""
import csv
import re
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

from fealpy.backend import backend_manager as bm
from fealpy.opt import initialize

from course_data_loader import CourseDataLoader
from dataset_builder import DatasetBuilder
from priority_course_builder import PriorityCourseBuilder
from school_course_loader import SchoolCourseLoader
from timetable_config import TimetableConfig
from timetable_options import TimetableOptions
from timetable_v3 import TimetableV3
from week_constraint_builder import WeekConstraintBuilder
from timetable_example import (
    BASE_DIR,
    DEFAULT_COURSE_DATASET,
    DEFAULT_GLOBAL_FORBIDDEN,
    DEFAULT_WEEKS,
    DEFAULT_DAYS_PER_WEEK,
    DEFAULT_SLOTS_PER_DAY,
    DEFAULT_POPULATION_SIZE,
    CALLER_DEFAULT_WEEKS,
    CALLER_DEFAULT_SLOTS_PER_DAY,
    _resolve_path,
    _resolve_dataset_path,
    _normalize_option,
    _load_calendar,
    _normalize_global_forbidden,
    _normalize_algorithm_time,
    _normalize_positive_int,
)


def parse_gbest(log_path):
    """从运行日志中解析 gbest 向量和 Running time。"""
    raw = Path(log_path).read_bytes()
    text = None
    for enc in ("utf-8-sig", "utf-16"):
        try:
            text = raw.decode(enc)
            if "Running time:" in text:
                break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw.decode("utf-8", errors="replace")
    match = re.search(
        r"gbest:\s*\[(.*?)\]\s*Running time:\s*([\d.]+)", text, re.S
    )
    if not match:
        raise ValueError(f"日志中未找到 gbest / Running time: {log_path}")
    values = [float(x) for x in re.findall(r"[-+]?\d+\.\d+", match.group(1))]
    runtime = float(match.group(2))
    return np.array(values), runtime


def build_scheduling():
    """与 timetable_example.run_timetable 完全一致的建模流程（不含导出）。"""
    option = _normalize_option({})
    calendar_data = _load_calendar(option)
    weeks = _normalize_algorithm_time(DEFAULT_WEEKS, DEFAULT_WEEKS, CALLER_DEFAULT_WEEKS)
    days_per_week = _normalize_positive_int(DEFAULT_DAYS_PER_WEEK, DEFAULT_DAYS_PER_WEEK)
    slots_per_day = _normalize_algorithm_time(
        DEFAULT_SLOTS_PER_DAY, DEFAULT_SLOTS_PER_DAY, CALLER_DEFAULT_SLOTS_PER_DAY
    )
    global_forbidden = _normalize_global_forbidden(None)
    course_dataset_path = _resolve_dataset_path(None)

    loader = SchoolCourseLoader(
        teacher_task_path=_resolve_path(None, "教师任务落实.xlsx"),
        semester_task_path=_resolve_path(None, "学期任务落实.xlsx"),
        class_student_map_path=_resolve_path(None, "教学班学生构成情况中间表2.csv"),
        priority_courses_path=_resolve_path(None, "先行排课课程.xlsx"),
        dormitory_distance_path=_resolve_path(None, "宿舍区到教学区距离表.xlsx"),
        room_info_path=_resolve_path(None, "教室信息表.xlsx"),
        class_info_path=_resolve_path(None, "班级信息表.xlsx"),
        calendar_data=calendar_data,
    )
    loader.load()

    priority_builder = PriorityCourseBuilder(loader.priority_courses_df, loader.class_info_df)
    fixed_courses, training_blocks = priority_builder.build()

    config = TimetableConfig(
        weeks=weeks,
        days_per_week=days_per_week,
        slots_per_day=slots_per_day,
        global_forbidden=global_forbidden,
    )

    templates = CourseDataLoader(course_dataset_path).load()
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
        teacher_task_file=loader.teacher_task_path,
    ).build()

    unit_duration = bm.array([d[0] for d in problem.unit_session_durations])

    options = TimetableOptions(
        templates=templates,
        start_week=problem.unit_start_week - 1,
        end_week=problem.unit_end_week - 1,
        weeks=weeks,
        days_per_week=days_per_week,
        slots_per_day=slots_per_day,
        num_classes=problem.unit_class.shape[1],
        num_teachers=problem.unit_teacher.shape[1],
        num_rooms=problem.num_rooms,
        room_metadata=problem.room_metadata,
        unit_class=problem.unit_class,
        unit_duration=unit_duration,
        problem=problem,
        session_of_block=problem.session_of_block,
        session_teacher=problem.session_teacher,
        session_class=problem.session_class,
        session_rooms=problem.session_rooms,
        session_start_week=problem.session_start_week - 1,
        session_end_week=problem.session_end_week - 1,
        session_duration=problem.session_duration,
        session_spw=problem.session_spw,
        session_order=problem.session_order,
        session_has_order=problem.session_has_order,
        session_types=problem.session_types,
        session_repeat_group=problem.session_repeat_group,
        session_repeat_index=problem.session_repeat_index,
        session_repeat_count=problem.session_repeat_count,
        session_student_count=problem.session_student_count,
        session_blocked_week_mask=problem.session_blocked_week_mask,
        fixed_courses=fixed_courses,
        spw=problem.unit_sessions_per_week,
        forbidden_time=problem.forbidden_time,
        preferred_time=problem.preferred_time,
        global_forbidden_time=problem.global_forbidden_time,
        w_conflict=100000,
        w_room_capacity_conflict=10,
        w_teacher_conflict=10,
        w_class_conflict=10,
        w_forbidden=50,
        w_preferred=50,
    )

    return TimetableV3(options), templates


def independent_conflict_check(scheduling, day_s, slot_s):
    """按周展开，独立统计教师/班级重叠次数与全局禁排命中次数。"""
    forbidden_set = set(DEFAULT_GLOBAL_FORBIDDEN)
    forbidden_hits = 0
    teacher_conflict = 0
    class_conflict = 0

    for w in range(scheduling.weeks):
        active = [
            i for i in range(scheduling.num_sessions)
            if int(scheduling.session_start_week[i]) <= w <= int(scheduling.session_end_week[i])
            and not bool(scheduling.session_blocked_week_mask[i, w])
        ]
        if not active:
            continue
        teacher_at = {}
        class_at = {}
        for i in active:
            d = int(day_s[i])
            st = int(slot_s[i])
            dur = int(scheduling.session_duration[i])
            teachers = [j for j in range(scheduling.num_teachers)
                        if bool(scheduling.session_teacher[i, j])]
            classes = [j for j in range(scheduling.num_classes)
                       if bool(scheduling.session_class[i, j])]
            for s in range(st, st + dur):
                t = d * scheduling.slots_per_day + s
                if (d, s) in forbidden_set:
                    forbidden_hits += 1
                for tid in teachers:
                    prev = teacher_at.setdefault((w, t, tid), [])
                    if prev:
                        teacher_conflict += 1
                    prev.append(i)
                for cid in classes:
                    prev = class_at.setdefault((w, t, cid), [])
                    if prev:
                        class_conflict += 1
                    prev.append(i)
    return forbidden_hits, teacher_conflict, class_conflict


def main():
    log_path = sys.argv[1] if len(sys.argv) > 1 else str(BASE_DIR / "run_log_20260818.txt")
    gbest, runtime_log = parse_gbest(log_path)
    print(f"日志: {log_path}")
    print(f"日志中的 Running time: {runtime_log:.2f} s")
    print(f"gbest 维度: {gbest.shape[0]} (课程单元数)")

    t0 = time.perf_counter()
    scheduling, templates = build_scheduling()
    build_time = time.perf_counter() - t0
    print(f"问题重建耗时: {build_time:.1f} s")
    print(f"课程单元数: {scheduling.problem.n_course}, session 数: {scheduling.num_sessions}")
    print(f"班级数: {scheduling.num_classes}, 教师数: {scheduling.num_teachers}")
    print(f"教室类型数与容量: {list(scheduling.num_rooms)}")

    fitness = float(scheduling.evaluate(gbest[None, :])[0])
    print(f"独立重建后 evaluate(gbest): {fitness}")

    day_u, idx_u = scheduling._decode_time(gbest[None, :])
    day_s, slot_s = scheduling._expand_sessions(day_u, idx_u)
    day_s, slot_s = day_s[0], slot_s[0]

    forbidden_hits, teacher_conflict, class_conflict = independent_conflict_check(
        scheduling, day_s, slot_s
    )
    print(f"全局禁排命中数(独立检查): {forbidden_hits}")
    print(f"教师重叠数(独立检查): {teacher_conflict}")
    print(f"班级重叠数(独立检查): {class_conflict}")

    print("session 星期分布:", dict(sorted(Counter(int(d) for d in day_s).items())))
    print("session 起始节次分布:", dict(sorted(Counter(int(s) for s in slot_s).items())))
    bound_count = int(np.sum((np.abs(gbest - (-0.5)) < 1e-6) | (np.abs(gbest - 49.5) < 1e-6)))
    print(f"gbest 顶在上下界的变量数: {bound_count}/{gbest.shape[0]}")

    lb, ub = scheduling.get_bounds()
    x0 = initialize(DEFAULT_POPULATION_SIZE, gbest.shape[0], ub, lb)
    f0 = scheduling.evaluate(x0)
    print(
        f"随机初始种群(100) fitness: mean={float(bm.mean(f0)):.3f}, "
        f"min={float(bm.min(f0)):.3f}, max={float(bm.max(f0)):.3f}"
    )

    out_csv = BASE_DIR / "gbest_decoded_schedule.csv"
    with open(out_csv, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow([
            "session_id", "unit_id", "课程名", "课程类型", "班级", "教师",
            "开始周", "结束周", "星期", "起始节次", "结束节次", "时长",
        ])
        for i in range(scheduling.num_sessions):
            tpl = templates[i]
            d = int(day_s[i])
            st = int(slot_s[i])
            dur = int(scheduling.session_duration[i])
            writer.writerow([
                i + 1,
                int(scheduling.session_of_block[i]) + 1,
                tpl.name,
                ",".join(tpl.course_types),
                "、".join(tpl.class_names),
                "、".join(tpl.teacher_names),
                int(scheduling.session_start_week[i]) + 1,
                int(scheduling.session_end_week[i]) + 1,
                d + 1,
                st + 1,
                st + dur,
                dur,
            ])
    print(f"解码课表已导出: {out_csv}")
    print(f"校验总耗时: {time.perf_counter() - t0:.1f} s")


if __name__ == "__main__":
    main()
