"""迁移的调度领域规则，保留原数值与并列选择语义。"""

from __future__ import annotations
from campus_traffic.scheduling.scheduling_config import (
    DEFAULT_AVERAGE_SPEED_KMH,
    DEFAULT_WINDOW_DURATION_HOURS,
)
import math
from typing import Sequence
import numpy as np
from campus_traffic.scheduling.scheduling_types import FleetConfig
from campus_traffic.scheduling.models.vehicle_allocations import LINE_COUNT
from campus_traffic.scheduling.scheduling_types import SchedulingError
from campus_traffic.scheduling.models.vehicle_allocations import validate_allocation


def theoretical_line_capacity(
    allocation: Sequence[int],
    route_lengths_m: Sequence[float],
    fleet: FleetConfig = FleetConfig(),
    average_speed_kmh: float = DEFAULT_AVERAGE_SPEED_KMH,
    window_duration_hours: float = DEFAULT_WINDOW_DURATION_HOURS,
) -> np.ndarray:
    vehicles = np.asarray(validate_allocation(allocation, fleet), dtype=float)
    return capacity_for_vehicles(vehicles, route_lengths_m, fleet, average_speed_kmh, window_duration_hours)


def capacity_for_vehicles(vehicles, route_lengths_m, fleet, average_speed_kmh, window_duration_hours):
    """已由调用方按对应模型校验的车辆配置的公共容量公式。"""
    lengths_km = np.asarray(route_lengths_m, dtype=float) / 1000.0
    if (
        lengths_km.shape != (LINE_COUNT,)
        or not np.isfinite(lengths_km).all()
        or (lengths_km <= 0).any()
    ):
        raise SchedulingError("线路长度必须包含三个正有限数值")
    if not math.isfinite(float(average_speed_kmh)) or average_speed_kmh <= 0:
        raise SchedulingError("平均速度必须是正有限数值")
    if not math.isfinite(float(window_duration_hours)) or window_duration_hours <= 0:
        raise SchedulingError("窗口时长必须是正有限数值")
    trip_equivalents = window_duration_hours * average_speed_kmh / lengths_km
    return fleet.vehicle_capacity * vehicles * trip_equivalents


def enumerated_line_capacities(
    allocations, route_lengths_m, fleet, average_speed_kmh, window_duration_hours
):
    """枚举矩阵运力；保留原矩阵实现的乘除顺序，避免改变并列判定。"""
    lengths_km = np.asarray(route_lengths_m, dtype=float) / 1000.0
    return (
        fleet.vehicle_capacity
        * allocations
        * window_duration_hours
        * average_speed_kmh
        / lengths_km
    )


def paired_capacity_factors(
    route_lengths_m, fleet, average_speed_kmh, window_duration_hours
):
    """联合配置对的公共系数；保持原系数先算、再乘车辆数的顺序。"""
    lengths_km = np.asarray(route_lengths_m) / 1000.0
    return (
        fleet.vehicle_capacity * window_duration_hours * average_speed_kmh / lengths_km
    )
