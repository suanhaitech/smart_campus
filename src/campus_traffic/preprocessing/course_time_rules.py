"""按实际上下课时间生成行程，同一阶段内相邻节次可直接衔接。"""
from datetime import datetime, timedelta
from campus_traffic.contracts import PROFILE


def shift(time, minutes):
    return (datetime.strptime(time, "%H:%M") + timedelta(minutes=minutes)).strftime("%H:%M")


START_TIME_MAP = {i: a for i, (a, b) in enumerate(PROFILE["slots"], 1)}
END_TIME_MAP = {i: b for i, (a, b) in enumerate(PROFILE["slots"], 1)}
PERIOD_START_SLOTS = frozenset({1, 5, 9})
PERIOD_BY_START_SLOT = {i: ("morning" if i <= 4 else "afternoon" if i <= 8 else "evening")
                        for i in START_TIME_MAP}
PERIOD_BY_ENTRY_TIME = {t: PERIOD_BY_START_SLOT[i] for i, t in START_TIME_MAP.items()}
PERIOD_BY_RETURN_TIME = {t: PERIOD_BY_START_SLOT[i] for i, t in END_TIME_MAP.items()}
DIRECT_TRANSITIONS = frozenset((i-1, i) for i in START_TIME_MAP if i not in PERIOD_START_SLOTS)
DIRECT_NEXT_START_BY_END = dict(DIRECT_TRANSITIONS)
DIRECT_PREVIOUS_END_BY_START = {b: a for a, b in DIRECT_TRANSITIONS}
DIRECT_END_TO_START_TIME = {END_TIME_MAP[a]: START_TIME_MAP[b] for a, b in DIRECT_TRANSITIONS}
DIRECT_START_TO_PREVIOUS_END_TIME = {b: a for a, b in DIRECT_END_TO_START_TIME.items()}
COURSE_START_TO_DORMITORY_DEPARTURE_TIME = {t: shift(t, -30) for t in PERIOD_BY_ENTRY_TIME}
DORMITORY_DEPARTURE_TO_COURSE_START_TIME = {b: a for a,b in COURSE_START_TO_DORMITORY_DEPARTURE_TIME.items()}
COURSE_END_TO_DORMITORY_ARRIVAL_TIME = {t: shift(t, 30) for t in PERIOD_BY_RETURN_TIME}

def expected_next_start_slot(end_slot: int) -> int | None:
    """如果存在，返回唯一允许直接衔接的下一课程起始课位。"""
    return DIRECT_NEXT_START_BY_END.get(end_slot)

def expected_previous_end_slot(start_slot: int) -> int | None:
    """如果存在，返回唯一允许直接衔接的上一课程结束课位。"""
    return DIRECT_PREVIOUS_END_BY_START.get(start_slot)
