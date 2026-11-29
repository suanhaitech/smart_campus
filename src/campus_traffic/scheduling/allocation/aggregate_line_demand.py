"""站点均分、线路聚合和日级整数化的唯一实现。"""

from __future__ import annotations
import math
from dataclasses import dataclass
from typing import Sequence
import pandas as pd

EVENT_KEY_COLUMNS = ("week", "day_of_week", "demand_event_time")


DAILY_KEY_COLUMNS = ("week", "day_of_week")


EXPECTED_LINE_IDS = (1, 2, 3)


FLOAT_TOLERANCE = 1e-6


class DemandAggregationError(RuntimeError):
    """输入或结果的阻断性校验失败时抛出。"""


@dataclass(frozen=True)
class RouteDiagnostics:
    line_ids: tuple[int, ...]
    parsed_stop_count: int
    repeated_station_line_count: int
    unmatched_route_stations: tuple[str, ...]


@dataclass(frozen=True)
class ValidationSummary:
    event_passed: bool
    event_failure_count: int
    event_max_absolute_error: float
    daily_passed: bool
    daily_failure_count: int
    daily_max_absolute_error: float
    completeness_passed: bool
    missing_daily_line_keys: tuple[str, ...]
    station_negative_count: int
    line_negative_count: int
    daily_non_integer_count: int
    original_total: float
    time_line_total: float
    daily_line_total: float

    @property
    def all_blocking_checks_passed(self) -> bool:
        return (
            self.event_passed
            and self.daily_passed
            and self.completeness_passed
            and self.station_negative_count == 0
            and self.line_negative_count == 0
            and self.daily_non_integer_count == 0
        )


def parse_route_table(raw):
    from ..routes.parse_route_table import parse_route_table as parse_routes

    return parse_routes(raw).station_occurrences


def build_station_line_mapping(
    route_raw: pd.DataFrame, stations: pd.DataFrame
) -> tuple[pd.DataFrame, RouteDiagnostics]:
    occurrences = parse_route_table(route_raw)
    line_ids = tuple(sorted(int(value) for value in occurrences["line_id"].unique()))
    if line_ids != EXPECTED_LINE_IDS:
        raise DemandAggregationError(
            f"路线表线路集合应为 {EXPECTED_LINE_IDS}，实际为 {line_ids}"
        )

    unique_pairs = occurrences.drop_duplicates(["station_name", "line_id"])
    repeated_count = len(occurrences) - len(unique_pairs)
    known_names = set(stations["station_name"])
    unmatched_route_stations = tuple(
        sorted(set(unique_pairs["station_name"]) - known_names)
    )
    mapping = unique_pairs.merge(
        stations, on="station_name", how="inner", validate="many_to_one"
    )
    mapping["line_count"] = mapping.groupby("station_id")["line_id"].transform(
        "nunique"
    )
    mapping = (
        mapping.loc[:, ["station_id", "station_name", "line_id", "line_count"]]
        .sort_values(["station_id", "line_id"], kind="stable")
        .reset_index(drop=True)
    )
    if bool(mapping.duplicated(["station_id", "line_id"]).any()):
        raise DemandAggregationError("标准化映射仍存在重复 station_id—line_id")

    diagnostics = RouteDiagnostics(
        line_ids=line_ids,
        parsed_stop_count=len(occurrences),
        repeated_station_line_count=repeated_count,
        unmatched_route_stations=unmatched_route_stations,
    )
    return mapping, diagnostics


def validate_station_coverage(
    demand: pd.DataFrame, stations: pd.DataFrame, mapping: pd.DataFrame
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    demand_ids = set(demand["station_id"])
    catalog_ids = set(stations["station_id"])
    mapped_ids = set(mapping["station_id"])
    missing_catalog = tuple(sorted(demand_ids - catalog_ids))
    missing_routes = tuple(sorted(demand_ids - mapped_ids))
    return missing_catalog, missing_routes


def allocate_and_aggregate(
    demand: pd.DataFrame, mapping: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    allocated = demand.merge(
        mapping, on="station_id", how="left", validate="many_to_many"
    )
    if bool(allocated[["line_id", "line_count"]].isna().any().any()):
        missing = sorted(
            allocated.loc[allocated["line_id"].isna(), "station_id"].unique()
        )
        raise DemandAggregationError(f"需求分摊时仍有未匹配站点：{missing}")
    allocated["allocated_demand"] = (
        allocated["predicted_boarding_count"] / allocated["line_count"]
    )

    line_by_time = (
        allocated.groupby([*EVENT_KEY_COLUMNS, "line_id"], as_index=False, sort=True)[
            "allocated_demand"
        ]
        .sum()
        .rename(columns={"allocated_demand": "predicted_demand"})
    )
    line_by_time["line_id"] = line_by_time["line_id"].astype("int64")

    return aggregate_line_table(line_by_time)


def aggregate_line_table(line_by_time: pd.DataFrame):
    daily = (
        line_by_time.groupby(
            [*DAILY_KEY_COLUMNS, "line_id"], as_index=False, sort=True
        )["predicted_demand"]
        .sum()
        .rename(columns={"predicted_demand": "daily_predicted_demand"})
    )
    daily = integerize_grouped_demand(
        daily,
        DAILY_KEY_COLUMNS,
        "daily_predicted_demand",
    )
    wide = daily.pivot(
        index=list(DAILY_KEY_COLUMNS),
        columns="line_id",
        values="daily_predicted_demand",
    )
    wide.columns = [f"line_{int(line_id)}_demand" for line_id in wide.columns]
    wide = wide.reset_index()
    line_columns = [f"line_{line_id}_demand" for line_id in EXPECTED_LINE_IDS]
    missing_columns = [column for column in line_columns if column not in wide.columns]
    if missing_columns:
        raise DemandAggregationError(f"宽表缺少线路列且未自动填补：{missing_columns}")
    wide = wide.loc[:, [*DAILY_KEY_COLUMNS, *line_columns]]
    wide["total_demand"] = wide[line_columns].sum(axis=1)
    return line_by_time, daily, wide


def integerize_grouped_demand(
    frame: pd.DataFrame,
    group_columns: Sequence[str],
    value_column: str,
) -> pd.DataFrame:
    """使用最大余数法生成整数，同时保持群体总数。"""

    result = frame.copy()
    result["_floor"] = result[value_column].map(math.floor).astype("int64")
    result["_fraction"] = result[value_column] - result["_floor"]
    exact_total = result.groupby(list(group_columns))[value_column].transform("sum")
    rounded_total = exact_total.round()
    if bool(exact_total.sub(rounded_total).abs().gt(FLOAT_TOLERANCE).any()):
        raise DemandAggregationError("整数化前的分组需求总量不是整数")
    floor_total = result.groupby(list(group_columns))["_floor"].transform("sum")
    result["_remainder_units"] = rounded_total.astype("int64") - floor_total

    order_columns = [*group_columns, "_fraction", "line_id"]
    ascending = [True] * len(group_columns) + [False, True]
    ordered = result.sort_values(
        order_columns, ascending=ascending, kind="stable"
    ).copy()
    ordered["_remainder_rank"] = ordered.groupby(
        list(group_columns), sort=False
    ).cumcount()
    result["_remainder_rank"] = ordered["_remainder_rank"]
    result[value_column] = result["_floor"] + result["_remainder_rank"].lt(
        result["_remainder_units"]
    ).astype("int64")
    return result.loc[:, frame.columns]


def validate_results(
    demand: pd.DataFrame,
    line_by_time: pd.DataFrame,
    daily: pd.DataFrame,
    tolerance: float,
) -> ValidationSummary:
    if tolerance < 0:
        raise DemandAggregationError("浮点容差不能为负数")

    original_by_event = demand.groupby(list(EVENT_KEY_COLUMNS), sort=True)[
        "predicted_boarding_count"
    ].sum()
    result_by_event = line_by_time.groupby(list(EVENT_KEY_COLUMNS), sort=True)[
        "predicted_demand"
    ].sum()
    event_error = original_by_event.sub(result_by_event, fill_value=0).abs()

    original_by_day = demand.groupby(list(DAILY_KEY_COLUMNS), sort=True)[
        "predicted_boarding_count"
    ].sum()
    result_by_day = daily.groupby(list(DAILY_KEY_COLUMNS), sort=True)[
        "daily_predicted_demand"
    ].sum()
    daily_error = original_by_day.sub(result_by_day, fill_value=0).abs()

    valid_days = demand.loc[:, list(DAILY_KEY_COLUMNS)].drop_duplicates()
    expected_daily_lines = pd.MultiIndex.from_frame(
        valid_days.merge(pd.DataFrame({"line_id": EXPECTED_LINE_IDS}), how="cross").loc[
            :, [*DAILY_KEY_COLUMNS, "line_id"]
        ]
    )
    actual_daily_lines = pd.MultiIndex.from_frame(
        daily.loc[:, [*DAILY_KEY_COLUMNS, "line_id"]]
    )
    missing_keys = expected_daily_lines.difference(actual_daily_lines)
    missing_key_text = tuple(
        f"week={week}, day_of_week={day}, line_id={line_id}"
        for week, day, line_id in missing_keys
    )
    station_negative_count = int(demand["predicted_boarding_count"].lt(0).sum())
    line_negative_count = int(line_by_time["predicted_demand"].lt(-tolerance).sum())
    daily_non_integer_count = int(
        daily["daily_predicted_demand"]
        .sub(daily["daily_predicted_demand"].round())
        .abs()
        .gt(tolerance)
        .sum()
    )

    summary = ValidationSummary(
        event_passed=bool(event_error.le(tolerance).all()),
        event_failure_count=int(event_error.gt(tolerance).sum()),
        event_max_absolute_error=float(event_error.max()) if len(event_error) else 0.0,
        daily_passed=bool(daily_error.le(tolerance).all()),
        daily_failure_count=int(daily_error.gt(tolerance).sum()),
        daily_max_absolute_error=float(daily_error.max()) if len(daily_error) else 0.0,
        completeness_passed=len(missing_keys) == 0,
        missing_daily_line_keys=missing_key_text,
        station_negative_count=station_negative_count,
        line_negative_count=line_negative_count,
        daily_non_integer_count=daily_non_integer_count,
        original_total=float(demand["predicted_boarding_count"].sum()),
        time_line_total=float(line_by_time["predicted_demand"].sum()),
        daily_line_total=float(daily["daily_predicted_demand"].sum()),
    )
    if not summary.all_blocking_checks_passed:
        raise DemandAggregationError(f"结果校验未通过：{summary}")
    return summary
