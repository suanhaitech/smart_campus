"""迁移的调度领域规则，保留原数值与并列选择语义。"""

from __future__ import annotations
import math
from dataclasses import dataclass, field, asdict
from campus_traffic.scheduling.scheduling_types import SchedulingError

DEFAULT_AVERAGE_SPEED_KMH = 30.0
DEFAULT_WINDOW_DURATION_HOURS = 0.5
DEFAULT_MAX_SHORT_GAP_REASSIGNED = 2
DEFAULT_SNAP_TOLERANCE_M = 5.0
DEFAULT_SENSITIVITY_LIMITS = (0, 1, 2, 3, 4)
DEFAULT_SENSITIVITY_SEEDS = (42, 43, 44, 45, 46)


@dataclass(frozen=True)
class FealpyGaConfig:
    population_size: int = 50
    max_iters: int = 100
    crossover_probability: float = 0.7
    mutation_probability: float = 0.05
    seed: int = 42

    def __post_init__(self) -> None:
        if (
            any(
                type(value) is not int
                for value in (self.population_size, self.max_iters, self.seed)
            )
            or self.seed < 0
        ):
            raise SchedulingError("GA 种群、迭代次数和种子必须为整数，种子不能为负数")
        if self.population_size < 2 or self.max_iters < 1:
            raise SchedulingError("GA 种群大小和迭代次数必须为正")
        if not 0 <= self.crossover_probability <= 1:
            raise SchedulingError("交叉概率必须位于 [0, 1]")
        if not 0 <= self.mutation_probability <= 1:
            raise SchedulingError("变异概率必须位于 [0, 1]")


from .scheduling_types import FleetConfig


@dataclass(frozen=True)
class SchedulingConfig:
    fleet: FleetConfig = field(default_factory=FleetConfig)
    ga: FealpyGaConfig = field(default_factory=FealpyGaConfig)
    allocation_method: str = "od_direct_equal"
    average_speed_kmh: float = DEFAULT_AVERAGE_SPEED_KMH
    window_duration_hours: float = DEFAULT_WINDOW_DURATION_HOURS
    max_reassigned: int = DEFAULT_MAX_SHORT_GAP_REASSIGNED
    snap_tolerance_m: float = DEFAULT_SNAP_TOLERANCE_M

    def __post_init__(self):
        if self.allocation_method not in ("od_direct_equal", "station_equal"):
            raise SchedulingError("不支持的线路分配方式")
        if type(self.max_reassigned) is not int or self.max_reassigned < 0:
            raise SchedulingError("短间隔调动车辆上限必须是非负整数")
        for value in (
            self.average_speed_kmh,
            self.window_duration_hours,
            self.snap_tolerance_m,
        ):
            if isinstance(value, bool) or not math.isfinite(value) or value <= 0:
                raise SchedulingError("速度、窗口时长和吸附容差必须是正有限值")

    def snapshot(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict):
            raise SchedulingError("调度参数必须是对象")
        data = dict(value)
        if "fleet" in data:
            if not isinstance(data["fleet"], dict):
                raise SchedulingError("fleet 必须是对象")
            for key, item in data["fleet"].items():
                if type(item) is not int:
                    raise SchedulingError("车辆参数必须是整数")
        if "fleet" in data:
            data["fleet"] = FleetConfig(**data["fleet"])
        if "ga" in data:
            data["ga"] = FealpyGaConfig(**data["ga"])
        return cls(**data)
