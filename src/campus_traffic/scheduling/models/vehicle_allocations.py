"""迁移的调度领域规则，保留原数值与并列选择语义。"""

from __future__ import annotations
from typing import Sequence
import numpy as np
from campus_traffic.scheduling.scheduling_types import FleetConfig
from campus_traffic.scheduling.scheduling_types import SchedulingError

LINE_COUNT = 3

FLOAT_TOLERANCE = 1e-10


def _as_allocation(values: Sequence[int]) -> tuple[int, int, int]:
    array = np.asarray(values)
    if array.shape != (LINE_COUNT,) or not np.issubdtype(array.dtype, np.integer):
        raise SchedulingError("车辆配置必须包含三个整数")
    return tuple((int(value) for value in array))


def validate_allocation(
    allocation: Sequence[int], fleet: FleetConfig
) -> tuple[int, int, int]:
    result = _as_allocation(allocation)
    if sum(result) != fleet.total_vehicles:
        raise SchedulingError(f"车辆配置总数必须为 {fleet.total_vehicles}")
    if min(result) < fleet.min_vehicles_per_line:
        raise SchedulingError(f"每条线路至少需要 {fleet.min_vehicles_per_line} 辆车")
    return result


def decode_allocation(
    weights: Sequence[float], fleet: FleetConfig = FleetConfig()
) -> tuple[int, int, int]:
    """使用最大余数法将连续权重转换为整数。"""
    values = np.asarray(weights, dtype=float)
    if values.shape != (LINE_COUNT,) or not np.isfinite(values).all():
        raise SchedulingError("GA 权重必须是包含三个有限数值的一维数组")
    values = np.maximum(values, 0.0)
    if float(values.sum()) <= FLOAT_TOLERANCE:
        values = np.ones(LINE_COUNT, dtype=float)
    remaining = fleet.total_vehicles - LINE_COUNT * fleet.min_vehicles_per_line
    quotas = remaining * values / values.sum()
    allocated = np.floor(quotas).astype(np.int64)
    remainder = remaining - int(allocated.sum())
    fractions = quotas - allocated
    order = sorted(range(LINE_COUNT), key=lambda index: (-fractions[index], index))
    for index in order[:remainder]:
        allocated[index] += 1
    return validate_allocation(allocated + fleet.min_vehicles_per_line, fleet)


def enumerate_feasible_allocations(fleet: FleetConfig = FleetConfig()) -> np.ndarray:
    allocations = [
        (line_1, line_2, fleet.total_vehicles - line_1 - line_2)
        for line_1 in range(fleet.min_vehicles_per_line, fleet.total_vehicles - 1)
        for line_2 in range(fleet.min_vehicles_per_line, fleet.total_vehicles - line_1)
        if fleet.total_vehicles - line_1 - line_2 >= fleet.min_vehicles_per_line
    ]
    return np.asarray(allocations, dtype=np.int64)


def select_balanced_optimum_index(
    fitness: np.ndarray, feasible: np.ndarray, fleet: FleetConfig = FleetConfig()
) -> int:
    """优先选择最接近平均分配的最优解，再按枚举顺序决胜。"""
    best = float(fitness.min())
    candidates = np.flatnonzero(
        np.isclose(fitness, best, atol=FLOAT_TOLERANCE, rtol=0.0)
    )
    balanced = np.asarray(decode_allocation((1.0, 1.0, 1.0), fleet))
    distances = np.abs(feasible[candidates] - balanced).sum(axis=1)
    return int(candidates[int(np.argmin(distances))])
