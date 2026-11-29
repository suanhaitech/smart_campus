"""迁移的调度领域规则，保留原数值与并列选择语义。"""

from __future__ import annotations
import math
from dataclasses import dataclass
import numpy as np
from campus_traffic.scheduling.models.calculate_capacity import (
    DEFAULT_AVERAGE_SPEED_KMH,
)
from campus_traffic.scheduling.models.calculate_capacity import (
    DEFAULT_WINDOW_DURATION_HOURS,
)
from campus_traffic.scheduling.models.vehicle_allocations import LINE_COUNT
from campus_traffic.scheduling.scheduling_types import SchedulingError


@dataclass(frozen=True)
class PeakWindowProblem:
    """一个三线路服务窗口的需求和运营参数。"""

    demand: tuple[float, float, float]
    route_lengths_m: tuple[float, float, float]
    average_speed_kmh: float = DEFAULT_AVERAGE_SPEED_KMH
    window_duration_hours: float = DEFAULT_WINDOW_DURATION_HOURS

    def __post_init__(self) -> None:
        demand = np.asarray(self.demand, dtype=float)
        lengths = np.asarray(self.route_lengths_m, dtype=float)
        if (
            demand.shape != (LINE_COUNT,)
            or not np.isfinite(demand).all()
            or (demand < 0).any()
        ):
            raise SchedulingError("窗口需求必须包含三个非负有限数值")
        if (
            lengths.shape != (LINE_COUNT,)
            or not np.isfinite(lengths).all()
            or (lengths <= 0).any()
        ):
            raise SchedulingError("线路长度必须包含三个正有限数值")
        if (
            not math.isfinite(float(self.average_speed_kmh))
            or self.average_speed_kmh <= 0
        ):
            raise SchedulingError("平均速度必须是正有限数值")
        if (
            not math.isfinite(float(self.window_duration_hours))
            or self.window_duration_hours <= 0
        ):
            raise SchedulingError("窗口时长必须是正有限数值")

    @property
    def demand_vector(self) -> np.ndarray:
        return np.asarray(self.demand, dtype=float)

    @property
    def total_demand(self) -> float:
        return float(self.demand_vector.sum())
