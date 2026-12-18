"""秋季课程、住宿、冲突和班级时间线回归测试。"""
import unittest
import pandas as pd
from campus_traffic.contracts import FALL_WINDOWS, FALL_WEEKS
from campus_traffic.preprocessing import build_class_timeline as timeline
from campus_traffic.preprocessing import course_time_rules as times
from campus_traffic.preprocessing.build_dorm_distribution import normalize_students


class FallRulesTest(unittest.TestCase):
    def test_times(self):
        self.assertEqual(len(FALL_WINDOWS) * len(FALL_WEEKS) * 5, 765)
        self.assertEqual(FALL_WINDOWS[-1], ('22:05', '22:35'))
        self.assertEqual(times.END_TIME_MAP[10], '21:10')
        self.assertEqual(times.END_TIME_MAP[11], '22:05')
        self.assertEqual(times.expected_next_start_slot(10), 11)
        self.assertIsNone(times.expected_next_start_slot(8))
        self.assertEqual(times.DIRECT_END_TO_START_TIME['08:45'], '08:55')
        self.assertNotIn('08:45', dict(FALL_WINDOWS))
        self.assertTrue(all(times.shift(a, 30) == b for a, b in FALL_WINDOWS))

    def test_dormitories(self):
        students = pd.DataFrame({'班级':['A','B'], '楼栋名称':['南苑1栋','西湖'], '学号':['01','02']})
        zones = ['南苑','西湖']
        data = normalize_students(students, zones)
        self.assertEqual(data['楼栋名称'].tolist(), zones)
        self.assertNotIn('学号', data.columns)
        with self.assertRaises(ValueError):
            normalize_students(students.assign(学号='01'), zones)

    def test_connected_intervals(self):
        courses = pd.DataFrame([
            ('A', 1, 2, 'T1'), ('A', 2, 3, 'T1'), ('A', 3, 4, 'T2'),
            ('A', 5, 8, 'T2'), ('A', 6, 7, 'T2'), ('A', 9, 11, 'T1'),
            ('B', 1, 2, 'T1'), ('B', 1, 2, 'T1'), ('C', 1, 2, 'T1')],
            columns=['class_name','start_slot','end_slot','building_id'])
        courses = courses.assign(week=2, day_of_week=1, session_id=range(9),
                                 _valid_day=True, _valid_slot=True)
        result = timeline.identify_schedule_conflicts(courses)
        self.assertEqual(result.group_count, 3)
        self.assertEqual(courses.loc[~result.conflict_mask].index.tolist(), [3,5,6,8])

    def test_cross_period(self):
        courses = pd.DataFrame([dict(session_id='A', start_slot=3, end_slot=11)])
        parts = timeline.split_periods(courses)
        self.assertEqual(list(zip(parts.start_slot, parts.end_slot)), [(3,4),(5,8),(9,11)])
        self.assertEqual(parts.session_id.tolist(), ['A'] * 3)
        self.assertEqual(parts.end_time.tolist(), ['11:50','18:20','22:05'])
