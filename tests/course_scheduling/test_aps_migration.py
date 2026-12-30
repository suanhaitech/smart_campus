"""排课迁移回归测试。所有输入均为合成数据。"""

import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, mock

import numpy as np
import pandas as pd
from fealpy.backend import backend_manager as bm

from nodes.course_scheduling.course_data_load import CourseDataLoadNode
from nodes.course_scheduling.course_file_read import CourseFileReadNode
from nodes.course_scheduling.course_scheduling_repair import CourseSchedulingRepairNode
from nodes.course_scheduling.course_timetable_export import CourseTimetableExportNode
from src.course_scheduling.course_data_loader import CourseDataLoader
from src.course_scheduling.dataset_builder import DatasetBuilder
from src.course_scheduling.repair_engine import RepairEngine
from src.course_scheduling.school_course_loader import SchoolCourseLoader
from src.course_scheduling.timetable_options import TimetableOptions
from src.course_scheduling.timetable_v3 import TimetableV3
from src.course_scheduling.training_block import TrainingBlock
from src.course_scheduling.week_scheduler import WeekScheduler


def fixed_course(day=0, duration=1, start_week=2, end_week=3):
    return SimpleNamespace(
        fixed_day=day, fixed_slot=0, duration=duration,
        start_week=start_week, end_week=end_week, class_names=["C0"],
    )


def timetable(*, shared=False, fixed=(), blocked=False, prefer=False):
    """两门每周一次的课，第一门课可关联两名教师和两个班级。"""
    zero = np.zeros(2, dtype=np.int32)
    one = zero + 1
    ids = np.arange(2, dtype=np.int32)
    relation = np.array([[1, int(shared)], [0, 1]], dtype=np.int32)
    preferred = np.zeros((2, 50), dtype=np.int32)
    if prefer:
        preferred[0, 2] = 1
    templates = [
        SimpleNamespace(
            name=f"课{i}",
            group_id=i,
            teacher_names=[f"T{i}"],
            class_names=[f"C{i}"],
            course_types=["理论"],
            course_rooms=[1],
            order=1,
        )
        for i in range(2)
    ]
    options = TimetableOptions(
        templates=templates,
        start_week=zero,
        end_week=one,
        unit_class=relation,
        unit_duration=one,
        room_metadata={"rooms": {}, "course_profiles": {}},
        weeks=2,
        days_per_week=5,
        slots_per_day=10,
        num_classes=2,
        num_teachers=2,
        num_rooms=np.array([999, 2]),
        forbidden_time=np.zeros_like(preferred),
        preferred_time=preferred,
        global_forbidden_time=np.zeros(50, dtype=np.int32),
        spw=one,
        session_of_block=ids,
        session_teacher=relation,
        session_class=relation,
        session_rooms=[[1], [1]],
        session_start_week=zero,
        session_end_week=one,
        session_duration=one,
        session_spw=one,
        session_order=one,
        session_has_order=zero,
        session_types=[[1], [1]],
        session_repeat_group=ids,
        session_repeat_index=zero,
        session_repeat_count=one,
        session_student_count=one,
        session_blocked_week_mask=np.array([[False, blocked], [False, False]]),
        fixed_courses=fixed,
        w_preferred=50,
        problem=SimpleNamespace(
            teacher_task_template_df=None,
            teacher_task_template_file=None,
            class_ids={"C0": 0, "C1": 1},
            teacher_ids={"T0": 0, "T1": 1},
        ),
    )
    return TimetableV3(options)


class SchedulingTests(TestCase):
    @classmethod
    def setUpClass(cls):
        previous = bm.backend_name
        bm.set_backend("numpy")
        cls.addClassCleanup(bm.set_backend, previous)

    def test_batch_counts_all_resources_and_skips_training(self):
        fixed = SimpleNamespace(
            fixed_day=0, fixed_slot=0, duration=1, start_week=1, end_week=2, class_names=["C1"]
        )
        model = timetable(shared=True, fixed=[fixed], blocked=True)
        day = np.zeros((2, 2), dtype=np.int32)
        slot = np.array([[0, 0], [0, 2]])
        teacher, classes, rooms, forbidden, fixed_hits = model._conflict_penalty(day, slot)
        np.testing.assert_array_equal(teacher, [1, 0])
        np.testing.assert_array_equal(classes, [1, 0])
        np.testing.assert_array_equal(fixed_hits, [2, 1])
        np.testing.assert_array_equal(rooms + forbidden, [0, 0])

    def test_repeated_room_types_and_multislot_sessions(self):
        duration = np.array([2, 2])
        options = replace(
            timetable().options,
            session_rooms=[[1, 1], [1]],
            session_duration=duration,
            unit_duration=duration,
        )
        model = TimetableV3(options)
        _, _, rooms, _, _ = model._conflict_penalty(
            np.zeros((3, 2), dtype=np.int32), np.array([[0, 0], [0, 1], [0, 2]])
        )
        np.testing.assert_array_equal(rooms, [4, 2, 0])
        result = model.repair(np.zeros(2))
        self.assertEqual(result["after"]["room"].item(), 0)

    def test_no_conflict_keeps_original_timetable(self):
        model = timetable()
        result = model.repair(np.array([0, 2]))
        self.assertEqual(result["before"]["total"].item(), 0)
        self.assertEqual(result["after"]["total"].item(), 0)
        np.testing.assert_array_equal(result["start_slot"], [[0, 2]])

    def test_preference_is_still_scored(self):
        scores = timetable(prefer=True).evaluate(np.array([[0, 0], [2, 0]]))
        np.testing.assert_array_equal(scores, [50, 0])

    def test_priority_course_uses_calendar_week_offset(self):
        model = timetable(fixed=[fixed_course(duration=2, start_week=1, end_week=2)])
        self.assertEqual(model.fixed_class_time_mask.sum(), 2)
        self.assertTrue(model.fixed_class_time_mask[0, 0, :2].all())
        self.assertFalse(model.fixed_class_time_mask[1].any())

    def test_repair_preserves_priority_courses_across_operators(self):
        x = np.zeros(2)
        for idx in range(4):
            with self.subTest(operator=idx):
                model = timetable(fixed=[fixed_course()])
                engine = RepairEngine(model)
                with mock.patch.object(
                    engine, "_select_operator", return_value=engine.destroy_operators[idx]
                ):
                    result = engine.repair(x)
                self.assertEqual(result["before"]["total"].item(), 2)
                self.assertEqual(result["after"]["total"].item(), 0)
                self.assertEqual(result["day"].shape, (1, 2))
                self.assertFalse(result["failure_report"])
                self.assertTrue(result["conflict_before"]["single"][0]["fixed"])
                self.assertEqual(len(result["best_history"]), 2)

    def test_infeasible_priority_course_reports_failure(self):
        fixed = [fixed_course(day=d, duration=10) for d in range(5)]
        result = timetable(fixed=fixed).repair(np.zeros(2))
        self.assertGreater(result["failure_report"][0]["fixed_reject"], 0)
        self.assertTrue(result["hard_conflict_rows"])
        self.assertTrue((result["day"] >= 0).all())

    def test_nodes_export_repaired_sessions_and_reports(self):
        model = timetable(fixed=[fixed_course()])
        outputs = CourseSchedulingRepairNode.run(scheduling=model, optimal_sol=np.zeros(2))
        self.assertIs(outputs["scheduling"], model)
        result = outputs["repair_result"]
        self.assertGreater(result["before"]["total"].item(), 0)
        self.assertEqual(result["after"]["total"].item(), 0)

        with TemporaryDirectory() as tmp:
            files = CourseTimetableExportNode.run(**outputs, storage=tmp)
            self.assertTrue(Path(files["timetable_file"]).is_file())
            rows = json.loads(Path(files["timetable_json"]).read_text(encoding="utf-8"))
            row = next(r for r in rows if r["teacher"] == "T0")
            self.assertEqual(row["day"], int(result["day"][0, 0]) + 1)
            self.assertEqual(row["start_slot"], int(result["start_slot"][0, 0]) + 1)
            for name in ("repair_failure_report", "hard_constraint_report", "soft_constraint_report"):
                self.assertTrue((Path(tmp) / "report" / f"{name}.xlsx").is_file())

    def test_teacher_json_uses_repaired_slots_only_for_matching_solution(self):
        model = timetable(fixed=[fixed_course()], blocked=True)
        x = np.zeros(2)
        result = model.repair(x)
        with TemporaryDirectory() as tmp:
            for candidate in (x.copy(), np.array([3, 0])):
                path = Path(model.output_result(candidate, tmp, write_json=True))
                rows = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
                row = next(r for r in rows if r["teacher"] == "T0")
                self.assertEqual(row["end_week"], 1)
                if candidate[0] == 0:
                    self.assertEqual(row["day"], int(result["day"][0, 0]) + 1)
                    self.assertEqual(row["start_slot"], int(result["start_slot"][0, 0]) + 1)
                else:
                    self.assertEqual(row["start_slot"], 4)

    def test_training_at_end_of_term_uses_earlier_weeks(self):
        graph = SimpleNamespace(
            nodes=[dict(id=0, order=1, teachers=[], logic_group_id=("课", ("C",)), duration=4)],
            topo_order=[0],
        )
        block = TrainingBlock("", "", "", ["C"], "", 8, 8)
        scheduler = WeekScheduler(graph, 8, training_blocks=[block])
        start, end, blocked = scheduler.apply_training_blocks({0: 5}, {0: 8})
        self.assertEqual((start[0], end[0], blocked[0]), (4, 8, {7}))

    def test_training_skips_disjoint_weeks_and_preserves_stage_length(self):
        blocks = [TrainingBlock("", "", "", ["C"], "", w, w) for w in (4, 6)]
        graph = SimpleNamespace(
            nodes=[
                dict(id=i, order=i + 1, teachers=[], logic_group_id=("课", ("C",)), duration=2)
                for i in range(2)
            ],
            topo_order=[0, 1],
        )
        scheduler = WeekScheduler(graph, 8, training_blocks=blocks)
        start, end, blocked = scheduler.apply_training_blocks({0: 2, 1: 4}, {0: 3, 1: 5})
        self.assertEqual(start, {0: 2, 1: 6})
        self.assertEqual(end, {0: 4, 1: 7})
        self.assertEqual(blocked, {0: {3, 5}, 1: {3, 5}})

    def test_nodes_pass_canonical_dataframe_without_workbook(self):
        units = [dict(
            course_name="课程", course_type="理论", teacher_key="T", class_composition="C",
            weekly_frequency=2, hours=8, single_hours=2, student_count=10,
            room_type=1, required_start_week=4, required_end_week=5,
        )]
        priority = pd.DataFrame([{
            "课程名": "工程训练", "教学班组成": "C", "排课起始周": 4, "排课结束周": 5,
        }])

        def load_tables(loader):
            loader.teacher_task_df = pd.DataFrame([{"课程名称": "课程", "教学班组成": "C"}])
            loader.priority_courses_df = priority
            return loader

        with TemporaryDirectory() as tmp:
            calendar = Path(tmp) / "Calendar.json"
            calendar.write_text("{}", encoding="utf-8")
            with (
                mock.patch.object(SchoolCourseLoader, "load", load_tables),
                mock.patch.object(SchoolCourseLoader, "parse_course_components") as parse,
                mock.patch.object(SchoolCourseLoader, "build_ordered_course_units", return_value=units),
                mock.patch.object(pd.DataFrame, "to_excel", side_effect=AssertionError("不应写中间文件")),
                mock.patch.object(CourseDataLoader, "_load_dataframe", side_effect=AssertionError("不应读中间文件")),
            ):
                loader = CourseFileReadNode.run(*(["table.xlsx"] * 7), str(calendar))["load"]
                self.assertIsInstance(loader.canonical_df, pd.DataFrame)
                data = CourseDataLoadNode.run(loader)["course_data"]
                parse.assert_called_once()
        self.assertEqual(len(data["templates"]), 2)
        template = data["templates"][0]
        training = data["training_blocks"][0]
        self.assertEqual((template.required_start_week, template.required_end_week), (3, 4))
        self.assertEqual((training.teaching_start_week, training.teaching_end_week), (3, 4))
        self.assertEqual(data["config"].weeks, 18)

    def test_course_data_node_only_requires_load(self):
        self.assertEqual([port.name for port in CourseDataLoadNode.inputs], ["load"])

    def test_teaching_class_and_deduplicated_student_count(self):
        row = dict.fromkeys(CourseDataLoader.REQUIRED_COLUMNS)
        row.update(
            课程="甲",
            课程类型="理论",
            教师="T",
            班级="C",
            每周次数=1,
            总课时数=4,
            单次课时=2,
            人数=10,
            教室类型=1,
            要求起始周=4,
            教学班="分班",
            主教学班="主班",
        )
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "courses.csv"
            pd.DataFrame([row]).to_csv(path, index=False)
            templates = CourseDataLoader(path).load()
        self.assertEqual(templates[0].required_start_week, 3)
        self.assertEqual(templates[0].teaching_class, "分班")
        self.assertEqual(templates[0].main_teaching_class, "主班")
        student = dict(
            教学班=" 主班 ",
            男生数=4,
            女生数=6,
            男生人数最多的楼栋名称="东",
            女生人数最多的楼栋名称="西",
        )
        builder = DatasetBuilder(
            templates,
            None,
            [],
            class_student_df=pd.DataFrame([student, student]),
            class_info_df=pd.DataFrame([dict(班级="C", 学院="工学院")]),
            dormitory_distance_df=pd.DataFrame({"宿舍区": ["东", "西"], "楼": [1, 2]}),
            room_info_df=pd.DataFrame(),
        )
        profiles = builder._build_room_metadata({"session_of_block": np.array([0])})[
            "course_profiles"
        ]
        self.assertEqual(profiles[0]["teaching_class"], "主班")
        self.assertEqual(profiles[0]["student_count"], 10)

    def test_aps_score_excludes_optional_preferences(self):
        model = TimetableV3(replace(timetable(prefer=True).options, include_preferences=False))
        np.testing.assert_array_equal(model.evaluate(np.array([[0, 0], [2, 0]])), [0, 0])

    def test_shared_teacher_hours_survive_generation_and_export(self):
        loader = mock.Mock()
        loader.parse_type_sequence.return_value = ["理论"]
        loader.parse_teacher_sequence.return_value = ["1甲", "2乙"]
        loader.resolve_lesson_room_type.return_value = 1
        group = {
            "course_name": "课程",
            "components": [
                dict(course_week_hours=4, note=None, course_type="理论", teaching_class="A",
                     teacher_key=name, hours=hours)
                for name, hours in [("1甲", 1), ("2乙", 3)]
            ],
        }
        lessons = SchoolCourseLoader.build_lesson_sequence(loader, group, 2)
        self.assertEqual([lesson["teacher_key"] for lesson in lessons], ["1甲;2乙", "2乙"])

        model = timetable()
        for sid, tpl in enumerate(model.templates):
            tpl.name = f"课程#{sid + 1}"
            tpl.class_names = ["C"]
            tpl.teacher_names = ["1甲", "2乙"]
        model.session_duration[:] = 2
        model.session_end_week[:] = 0
        model.teacher_task_template_df = pd.DataFrame([
            dict(课程名称="课程", 教学班组成="C", 教工号=i, 教师名称=name, 学时类型="理论学时", 任务学时=hours)
            for i, name, hours in [(1, "甲", 1), (2, "乙", 3)]
        ])
        units = model._build_teaching_units([{}, {}], [1, 0], [0, 2])
        records = model._build_teacher_task_records(units)
        self.assertEqual(records[2]["上课时间"], "2-2周星期1第3-3节")
        self.assertEqual(records[3]["上课时间"].splitlines(), ["2-2周星期1第4-4节", "2-2周星期2第1-2节"])
        table = model._build_course_table(units)
        self.assertEqual(len(table), 3)
        self.assertEqual(table["start_week"].tolist(), [1, 1, 1])
        self.assertEqual(table["end_week"].tolist(), [1, 1, 1])
        self.assertEqual(table["end_slot"].sum() - table["start_slot"].sum() + len(table), 4)

    def test_mixed_stages_match_by_teaching_class_and_time(self):
        model = timetable()
        for sid, tpl in enumerate(model.templates):
            tpl.name = f"课程#{sid + 1}"
            tpl.class_names = ["C"]
            tpl.teacher_names = ["1甲", "2乙"]
            tpl.course_types = ["理论", "实践"]
            tpl.course_rooms = [1, 0]
            tpl.teaching_class = "A"
        model.teacher_task_template_df = pd.DataFrame([
            dict(课程名称="课程", 教学班组成="C", 教工号=i, 教师名称=name,
                 教学班=cls, 学时类型=kind, 任务学时=hours)
            for i, name, cls, kind, hours in [
                (1, "甲", "B", "理论学时", 1), (1, "甲", "A", "理论学时", 1),
                (2, "乙", "A", "实践学时", 2),
            ]
        ])
        units = model._build_teaching_units([{}, {}], [3, 2], [0, 0])
        self.assertEqual(units[3][0].week, 2)
        self.assertEqual(units[2][0].week, 3)
        self.assertEqual(units[3][0].sid, 1)
        self.assertEqual(units[4][0].location, "不需要")
        self.assertEqual(model._build_teacher_task_records(units)[4]["上课时间"], "2-3周星期4第1-1节")

    def test_invalid_mixed_pattern_is_rejected(self):
        model = timetable()
        model.templates[0].course_types = ["理论", "实践"]
        with self.assertRaisesRegex(ValueError, "与课次不匹配"):
            model._build_teaching_units([{}, {}], [0, 1], [0, 0])
