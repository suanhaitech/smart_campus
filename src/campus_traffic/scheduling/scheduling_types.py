"""迁移的调度领域规则，保留原数值与并列选择语义。"""

from __future__ import annotations
import math
from dataclasses import dataclass


class SchedulingError(RuntimeError):
    """调度输入、解或求解器结果无效时抛出。"""


@dataclass(frozen=True)
class FleetConfig:
    """三线路日级问题的固定车队参数。"""

    total_vehicles: int = 30
    min_vehicles_per_line: int = 4
    vehicle_capacity: int = 16

    def __post_init__(self) -> None:
        if not isinstance(self.total_vehicles, int) or self.total_vehicles <= 0:
            raise SchedulingError("车辆总数必须为正整数")
        if (
            not isinstance(self.min_vehicles_per_line, int)
            or self.min_vehicles_per_line < 1
        ):
            raise SchedulingError("每线车辆下限必须为正整数")
        if self.total_vehicles < 3 * self.min_vehicles_per_line:
            raise SchedulingError("车辆总数不足以满足三条线路的车辆下限")
        if not isinstance(self.vehicle_capacity, int) or self.vehicle_capacity <= 0:
            raise SchedulingError("单车容量必须为正整数")


@dataclass(frozen=True)
class AllocationSolution:
    """与求解器无关的一组三线路配置结果。"""

    allocation: tuple[int, int, int]
    fitness: float
    solver_name: str
    convergence_curve: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        if len(self.allocation) != 3 or any(
            (not isinstance(value, int) or value < 1 for value in self.allocation)
        ):
            raise SchedulingError("车辆配置必须包含三个正整数")
        if not math.isfinite(self.fitness) or self.fitness < 0:
            raise SchedulingError("fitness 必须是非负有限数值")
        if not self.solver_name:
            raise SchedulingError("求解器名称不能为空")
        if any((not math.isfinite(value) for value in self.convergence_curve)):
            raise SchedulingError("收敛曲线包含非有限数值")
