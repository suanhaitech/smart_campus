from __future__ import annotations
from typing import Any
from dataclasses import dataclass
import math
from functools import partial
import numpy as np
import pandas as pd
from campus_traffic.contracts import make_issue as contract_issue
from campus_traffic.demand.prediction.demand_model_config import DemandModelConfig
DEFAULT_MODEL = DemandModelConfig()


STAGE_NAME = 'course_driven_station_demand'
make_issue = partial(contract_issue, stage=STAGE_NAME)

EARTH_MEAN_RADIUS_M = 6_371_008.8

def haversine_distance_m(
    origin_longitude: Any,
    origin_latitude: Any,
    destination_longitude: Any,
    destination_latitude: Any,
) -> np.ndarray:
    """计算同一坐标系统下以米为单位的大圆距离。"""

    lon1 = np.radians(np.asarray(origin_longitude, dtype="float64"))
    lat1 = np.radians(np.asarray(origin_latitude, dtype="float64"))
    lon2 = np.radians(np.asarray(destination_longitude, dtype="float64"))
    lat2 = np.radians(np.asarray(destination_latitude, dtype="float64"))
    delta_lon = lon2 - lon1
    delta_lat = lat2 - lat1
    haversine = (
        np.sin(delta_lat / 2.0) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin(delta_lon / 2.0) ** 2
    )
    angular_distance = 2.0 * np.arcsin(np.sqrt(np.clip(haversine, 0.0, 1.0)))
    return EARTH_MEAN_RADIUS_M * angular_distance

def distance_multiplier(distance_m: Any, model_config: DemandModelConfig | None = None) -> np.ndarray:
    """应用文档规定的精确距离分档。"""

    distances = np.asarray(distance_m, dtype="float64")
    model = model_config or DEFAULT_MODEL
    lower, upper = model.distance_thresholds_m
    short, medium, long = model.distance_multipliers
    return np.where(distances < lower, short, np.where(distances < upper, medium, long))

def scale_multiplier_effect(multiplier: Any, effect_scale: float) -> np.ndarray:
    """在单因素实验中缩放倍率相对 1 的偏差。"""

    if not math.isfinite(effect_scale) or effect_scale < 0.0:
        raise ValueError("effect_scale 必须为非负有限数值")
    values = np.asarray(multiplier, dtype="float64")
    return 1.0 + effect_scale * (values - 1.0)

def calculate_od_demand(
    flow_df: pd.DataFrame,
    location_coordinates: dict[str, tuple[float, float]],
    location_to_station: dict[str, str],
    *,
    base_boarding_rate: float | None = None,
    distance_effect_scale: float = 1.0,
    period_effect_scale: float = 1.0,
    trip_effect_scale: float = 1.0,
    model_config: DemandModelConfig | None = None,
) -> pd.DataFrame:
    """为 OD 附加模型参数；关键字覆盖仅用于单因素分析。"""

    model = model_config or DEFAULT_MODEL
    base_boarding_rate = model.base_boarding_rate if base_boarding_rate is None else base_boarding_rate
    if not math.isfinite(base_boarding_rate) or base_boarding_rate < 0.0:
        raise ValueError("base_boarding_rate 必须为非负有限数值")

    frame = flow_df.copy()
    origins = frame["origin_id"].map(location_coordinates)
    destinations = frame["destination_id"].map(location_coordinates)
    origin_lon = np.fromiter((value[0] for value in origins), dtype="float64")
    origin_lat = np.fromiter((value[1] for value in origins), dtype="float64")
    destination_lon = np.fromiter(
        (value[0] for value in destinations), dtype="float64"
    )
    destination_lat = np.fromiter(
        (value[1] for value in destinations), dtype="float64"
    )
    frame["distance_m"] = haversine_distance_m(
        origin_lon,
        origin_lat,
        destination_lon,
        destination_lat,
    )
    frame["distance_multiplier"] = scale_multiplier_effect(
        distance_multiplier(frame["distance_m"], model), distance_effect_scale
    )
    frame["period_multiplier"] = scale_multiplier_effect(
        frame["time"].map(model.period_multipliers).astype("float64"),
        period_effect_scale,
    )
    frame["trip_multiplier"] = scale_multiplier_effect(
        frame["flow_type"].map(model.trip_multipliers).astype("float64"),
        trip_effect_scale,
    )
    probability = (
        base_boarding_rate
        * frame["distance_multiplier"]
        * frame["period_multiplier"]
        * frame["trip_multiplier"]
    )
    frame["boarding_probability"] = probability.clip(lower=0.0, upper=1.0)
    frame["expected_boarding_count"] = (
        frame["student_count"].astype("float64") * frame["boarding_probability"]
    )
    frame["station_id"] = frame["origin_id"].map(location_to_station)
    frame["demand_event_time"] = frame["time"]
    return frame

def validate_od_demand(od_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验所有模型参数和计算所得 OD 值。"""

    issues: list[dict[str, str]] = []
    probability = od_df["boarding_probability"]
    if probability.isna().any() or not bool(probability.between(0.0, 1.0).all()):
        issues.append(
            make_issue(
                "od_demand",
                "invalid_boarding_probability",
                "所有 OD 的最终乘坐概率必须位于 0—1",
                source_id="boarding_probability",
            )
        )
    for column in (
        "distance_multiplier",
        "period_multiplier",
        "trip_multiplier",
    ):
        if od_df[column].isna().any() or not bool(od_df[column].gt(0).all()):
            issues.append(
                make_issue(
                    "od_demand",
                    "missing_probability_multiplier",
                    f"所有 OD 必须成功匹配 {column}",
                    source_id=column,
                )
            )
    expected = od_df["expected_boarding_count"]
    if expected.isna().any() or not bool(np.isfinite(expected).all()) or not bool(
        expected.ge(0).all()
    ):
        issues.append(
            make_issue(
                "od_demand",
                "invalid_expected_demand",
                "所有 OD 的需求期望必须为非负有限数值",
                source_id="expected_boarding_count",
            )
        )
    return issues


from campus_traffic.demand.prediction.aggregate_station_demand import build_complete_grid, attach_grid_indices, build_base_demand
from campus_traffic.demand.prediction.allocate_od_demand import build_od_base
from campus_traffic.demand.read_demand_inputs import validate_flow_schema, validate_and_normalize_flows, validate_flow_references

@dataclass(frozen=True)
class DemandCalculation:
    od: pd.DataFrame
    grid: pd.DataFrame
    stations: pd.DataFrame
    od_output: pd.DataFrame

def calculate_demand(flows, coordinates, station_ids, mapping, model_config=None, **effects):
    issues = validate_flow_schema(flows)
    if issues:
        raise BlockingValidationError(issues)
    normalized, issues = validate_and_normalize_flows(flows)
    issues += validate_flow_references(normalized, coordinates, mapping)
    if issues:
        raise BlockingValidationError(issues)
    from campus_traffic.contracts import DEMAND_EVENT_TIMES
    normalized = normalized.loc[normalized.time.isin(DEMAND_EVENT_TIMES)].reset_index(drop=True)
    od = calculate_od_demand(normalized, coordinates, mapping, model_config=model_config, **effects)
    issues = validate_od_demand(od)
    if issues:
        raise BlockingValidationError(issues)
    grid = build_complete_grid(station_ids)
    indexed = attach_grid_indices(od, grid)
    stations = build_base_demand(indexed, grid)
    if not math.isclose(float(stations.expected_boarding_count.sum()),float(indexed.expected_boarding_count.sum()),rel_tol=1e-12,abs_tol=1e-9):
        raise ValueError('确定性需求人数不守恒')
    return DemandCalculation(indexed, grid, stations, build_od_base(indexed, mapping, stations))

from campus_traffic.demand.diagnostics import BlockingValidationError
