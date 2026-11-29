"""迁移的调度领域规则，保留原数值与并列选择语义。"""

from __future__ import annotations
from campus_traffic.scheduling.scheduling_config import DEFAULT_MAX_SHORT_GAP_REASSIGNED
from dataclasses import dataclass
import numpy as np
from campus_traffic.scheduling.models.dynamic_window_capacity import PeakWindowProblem
from campus_traffic.scheduling.scheduling_types import SchedulingError

SHORT_GAP_WINDOWS = ("18:20", "19:00")


def reassigned_vehicles(
    first: tuple[int, int, int], second: tuple[int, int, int]
) -> int:
    """固定车队配置之间必须换线的车辆数。"""
    difference = sum((abs(second[index] - first[index]) for index in range(3)))
    if difference % 2:
        raise SchedulingError("等规模车辆配置的 L1 差必须为偶数")
    return difference // 2


@dataclass(frozen=True)
class ShortGapProblem:
    first: PeakWindowProblem
    second: PeakWindowProblem
    max_reassigned_vehicles: int = DEFAULT_MAX_SHORT_GAP_REASSIGNED

    def __post_init__(self) -> None:
        if (
            not isinstance(self.max_reassigned_vehicles, int)
            or self.max_reassigned_vehicles < 0
        ):
            raise SchedulingError("短间隔最大调动车辆数必须是非负整数")
        if self.first.route_lengths_m != self.second.route_lengths_m:
            raise SchedulingError("短间隔两个窗口的线路长度必须一致")
        if self.first.average_speed_kmh != self.second.average_speed_kmh:
            raise SchedulingError("短间隔两个窗口的平均速度必须一致")
        if self.first.window_duration_hours != self.second.window_duration_hours:
            raise SchedulingError("短间隔两个窗口的时长必须一致")

    @property
    def total_demand(self) -> float:
        return self.first.total_demand + self.second.total_demand


@dataclass(frozen=True)
class ShortGapSolution:
    first_allocation: tuple[int, int, int]
    second_allocation: tuple[int, int, int]
    fitness: float
    solver_name: str
    convergence_curve: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        for allocation in (self.first_allocation, self.second_allocation):
            if len(allocation) != 3 or any(
                (not isinstance(value, int) or value < 1 for value in allocation)
            ):
                raise SchedulingError("短间隔车辆配置必须包含三个正整数")
        if not np.isfinite(self.fitness) or self.fitness < 0:
            raise SchedulingError("短间隔 fitness 必须是非负有限数值")

    @property
    def reassigned(self) -> int:
        return reassigned_vehicles(self.first_allocation, self.second_allocation)
