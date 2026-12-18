"""活动与需求模型的参数契约；仅依赖标准库。"""

from __future__ import annotations
from campus_traffic.file_io import filesystem_path

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any




@dataclass(frozen=True)
class DemandModelConfig:
    base_boarding_rate: float = 0.15
    distance_thresholds_m: tuple[float, float] = (500.0, 1000.0)
    distance_multipliers: tuple[float, float, float] = (0.5, 1.0, 1.5)
    period_multipliers: dict[str, float] = field(default_factory=lambda: {
        "07:30": 1.2, "09:40": 1.0, "11:50": 1.0,
        "14:00": 1.15, "16:10": 1.0, "18:20": 1.0,
        "19:00": 1.05, "21:10": 1.1, "22:05": 1.1,
    })
    trip_multipliers: dict[str, float] = field(default_factory=lambda: {
        "return_dormitory": 1.0, "from_dormitory": 1.05, "next_class": 1.1,
        "to_canteen": 1.0, "from_canteen": 1.0, "canteen_to_class": 1.0,
    })

    def snapshot(self) -> dict[str, Any]:
        return json.loads(json.dumps(asdict(self)))


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{label} 必须为非负有限数值")
    return float(value)


def parse_demand_model(document: Any) -> DemandModelConfig:
    if not isinstance(document, dict):
        raise ValueError("demand_model 必须为 JSON 对象")
    defaults = DemandModelConfig().snapshot()
    unknown = set(document) - set(defaults)
    if unknown:
        raise ValueError(f"demand_model 包含未知字段：{sorted(unknown)}")
    values = {**defaults, **document}
    rate = _number(values["base_boarding_rate"], "base_boarding_rate")
    if rate > 1:
        raise ValueError("base_boarding_rate 必须位于 0—1")
    for name, length in (("distance_thresholds_m", 2), ("distance_multipliers", 3)):
        raw = values[name]
        if not isinstance(raw, (list, tuple)) or len(raw) != length:
            raise ValueError(f"{name} 必须包含 {length} 个数值")
        values[name] = tuple(_number(value, name) for value in raw)
    lower, upper = values["distance_thresholds_m"]
    if not 0 < lower < upper:
        raise ValueError("distance_thresholds_m 必须为递增的正数")
    for name in ("period_multipliers", "trip_multipliers"):
        raw = values[name]
        if not isinstance(raw, dict) or set(raw) != set(defaults[name]):
            raise ValueError(f"{name} 必须完整且仅包含默认时段或出行类型键")
        values[name] = {key: _number(raw[key], f"{name}.{key}") for key in defaults[name]}
    values["base_boarding_rate"] = rate
    return DemandModelConfig(**values)


def load_demand_model(path: Path | None = None) -> DemandModelConfig:
    if path is None:
        return DemandModelConfig()
    return parse_demand_model(json.loads(filesystem_path(path).read_text(encoding="utf-8-sig")))
