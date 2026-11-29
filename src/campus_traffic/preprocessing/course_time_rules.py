from __future__ import annotations
'课表流向和出行流向生成共用的课程时段规则。'
PERIOD_START_SLOTS = frozenset({1, 5, 9})
DIRECT_TRANSITIONS = frozenset({(2, 3), (6, 7)})
DIRECT_NEXT_START_BY_END = dict(DIRECT_TRANSITIONS)
DIRECT_PREVIOUS_END_BY_START = {start_slot: end_slot for end_slot, start_slot in DIRECT_TRANSITIONS}
PERIOD_BY_START_SLOT = {1: 'morning', 3: 'morning', 5: 'afternoon', 7: 'afternoon', 9: 'evening'}
PERIOD_BY_ENTRY_TIME = {'08:00': 'morning', '10:10': 'morning', '14:30': 'afternoon', '16:40': 'afternoon', '19:30': 'evening'}
COURSE_START_TO_DORMITORY_DEPARTURE_TIME = {'08:00': '07:30', '10:10': '09:40', '14:30': '14:00', '16:40': '16:10', '19:30': '19:00'}
DORMITORY_DEPARTURE_TO_COURSE_START_TIME = {departure_time: start_time for start_time, departure_time in COURSE_START_TO_DORMITORY_DEPARTURE_TIME.items()}
PERIOD_BY_RETURN_TIME = {'09:40': 'morning', '11:50': 'morning', '16:10': 'afternoon', '18:20': 'afternoon', '21:10': 'evening'}
COURSE_END_TO_DORMITORY_ARRIVAL_TIME = {'09:40': '10:10', '11:50': '12:20', '16:10': '16:40', '18:20': '18:50', '21:10': '21:40'}
DIRECT_END_TO_START_TIME = {'09:40': '10:10', '16:10': '16:40'}
DIRECT_START_TO_PREVIOUS_END_TIME = {start_time: end_time for end_time, start_time in DIRECT_END_TO_START_TIME.items()}

def expected_next_start_slot(end_slot: int) -> int | None:
    """如果存在，返回唯一允许直接衔接的下一课程起始课位。"""
    return DIRECT_NEXT_START_BY_END.get(end_slot)

def expected_previous_end_slot(start_slot: int) -> int | None:
    """如果存在，返回唯一允许直接衔接的上一课程结束课位。"""
    return DIRECT_PREVIOUS_END_BY_START.get(start_slot)
START_TIME_MAP = {1: '08:00', 3: '10:10', 5: '14:30', 7: '16:40', 9: '19:30'}
END_TIME_MAP = {2: '09:40', 4: '11:50', 6: '16:10', 8: '18:20', 10: '21:10'}
START_TO_END_TIME = {'08:00': '09:40', '10:10': '11:50', '14:30': '16:10', '16:40': '18:20', '19:30': '21:10'}
