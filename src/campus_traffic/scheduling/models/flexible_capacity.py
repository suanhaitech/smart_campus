"""V6 弹性配置、逐线服务底线和车辆调整规则。"""
from __future__ import annotations

import numpy as np

from ..scheduling_types import SchedulingError
from .calculate_capacity import capacity_for_vehicles
from .vehicle_allocations import FLOAT_TOLERANCE, _as_allocation


def validate_flexible_allocation(allocation, fleet):
    values = _as_allocation(allocation)
    if min(values) < fleet.min_vehicles_per_line or sum(values) > fleet.total_vehicles:
        raise SchedulingError("V6 配置超过车队上限或低于线路下限")
    return values


def enumerate_flexible_allocations(fleet):
    m, total = fleet.min_vehicles_per_line, fleet.total_vehicles
    return np.asarray([(a, b, c) for a in range(m, total - 2*m + 1)
                       for b in range(m, total - a - m + 1)
                       for c in range(m, total - a - b + 1)], dtype=np.int64)


def decode_flexible_allocation(weights, fleet):
    values = np.asarray(weights, dtype=float)
    if values.shape != (4,) or not np.isfinite(values).all():
        raise SchedulingError("V6 权重必须包含四个有限数值")
    values = np.maximum(values, 0)
    if values.sum() <= FLOAT_TOLERANCE:
        values = np.ones(4)
    quotas = (fleet.total_vehicles - 3*fleet.min_vehicles_per_line) * values / values.sum()
    counts = np.floor(quotas).astype(np.int64)
    order = sorted(range(4), key=lambda i: (-(quotas[i]-counts[i]), i))
    for i in order[:fleet.total_vehicles - 3*fleet.min_vehicles_per_line - int(counts.sum())]:
        counts[i] += 1
    return validate_flexible_allocation(counts[:3] + fleet.min_vehicles_per_line, fleet)


def vehicle_adjustment(first, second):
    delta = np.asarray(second, dtype=np.int64) - np.asarray(first, dtype=np.int64)
    increases = int(np.maximum(delta, 0).sum())
    decreases = int(np.maximum(-delta, 0).sum())
    return min(increases, decreases), max(increases-decreases, 0), max(decreases-increases, 0)


def flexible_supply_details(allocation, problem, fleet):
    values = validate_flexible_allocation(allocation, fleet)
    capacity = capacity_for_vehicles(np.asarray(values), problem.route_lengths_m, fleet,
                                    problem.average_speed_kmh, problem.window_duration_hours)
    return capacity, np.minimum(problem.demand_vector, capacity), np.maximum(0, problem.demand_vector-capacity)


def service_feasible_allocations(problem, baseline, fleet):
    feasible = enumerate_flexible_allocations(fleet)
    factors = capacity_for_vehicles(np.ones(3), problem.route_lengths_m, fleet,
                                   problem.average_speed_kmh, problem.window_duration_hours)
    unmet = np.maximum(0, problem.demand_vector - feasible * factors)
    limit = flexible_supply_details(baseline, problem, fleet)[2]
    result = feasible[np.all(unmet <= limit + FLOAT_TOLERANCE, axis=1)]
    if not len(result):
        raise SchedulingError("V6 服务底线无可行配置")
    return result
