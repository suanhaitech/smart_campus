"""生成和校验确定性站点需求展示数据。"""

from __future__ import annotations
import math
from typing import Any
import pandas as pd
from campus_traffic.contracts import (
    WEEKS as EXPECTED_WEEKS,
    DAYS_OF_WEEK as EXPECTED_WEEKDAYS,
    DEMAND_EVENT_TIMES as SERVICE_EVENT_TIMES,
    LEGACY_SERVICE_WINDOWS, SUPPORTED_GRIDS,
)
from campus_traffic.scheduling.allocation.calculate_service_metrics import (
    validate_record,
)
from .read_visualization_inputs import event_key

LEGACY_EVENT_TIMES = tuple(start for start, _ in LEGACY_SERVICE_WINDOWS)
DETERMINISTIC_EVENT_COUNT = (
    len(EXPECTED_WEEKS) * len(EXPECTED_WEEKDAYS) * len(SERVICE_EVENT_TIMES)
)
EVENT_KEY_COLUMNS = ("week", "day_of_week", "demand_event_time")
PRIMARY_KEY_COLUMNS = (*EVENT_KEY_COLUMNS, "station_id")


class DemandDataValidationError(ValueError):
    """源需求数据无法安全发布时抛出。"""


def _require_integer(frame: pd.DataFrame, column: str) -> pd.Series:
    values = pd.to_numeric(frame[column], errors="coerce")
    invalid = values.isna() | ~np_isfinite(values) | values.mod(1).ne(0)
    if bool(invalid.any()):
        raise DemandDataValidationError(
            f"字段 {column} 存在 {int(invalid.sum())} 条非整数或非有限值"
        )
    return values.astype("int64")


def np_isfinite(values: pd.Series) -> pd.Series:
    return values.map(
        lambda value: math.isfinite(float(value)) if pd.notna(value) else False
    )


def normalize_deterministic(
    frame: pd.DataFrame, station_names: dict[str, str]
) -> pd.DataFrame:
    columns = (
        *EVENT_KEY_COLUMNS,
        "station_id",
        "expected_boarding_count",
        "predicted_boarding_count",
    )
    missing = set(columns) - set(frame.columns)
    if missing:
        raise DemandDataValidationError(f"基准预测缺少字段：{sorted(missing)}")
    result = frame.loc[:, list(columns)].copy()
    if len(result) != DETERMINISTIC_EVENT_COUNT * len(station_names):
        raise DemandDataValidationError("基准预测网格行数不正确")
    result["week"] = _require_integer(result, "week")
    result["day_of_week"] = _require_integer(result, "day_of_week")
    result["predicted_boarding_count"] = _require_integer(
        result, "predicted_boarding_count"
    )
    result["expected_boarding_count"] = pd.to_numeric(
        result["expected_boarding_count"], errors="coerce"
    )
    if bool(
        (
            ~np_isfinite(result["expected_boarding_count"])
            | result["expected_boarding_count"].lt(0)
        ).any()
    ):
        raise DemandDataValidationError("期望乘车人数包含非法值")
    if bool(result["predicted_boarding_count"].lt(0).any()):
        raise DemandDataValidationError("取整预测人数包含负数")
    if bool(result.duplicated(list(PRIMARY_KEY_COLUMNS)).any()):
        raise DemandDataValidationError("基准预测存在重复事件站点主键")
    if set(result.week) != set(EXPECTED_WEEKS) or set(result.day_of_week) != set(
        EXPECTED_WEEKDAYS
    ):
        raise DemandDataValidationError("基准预测周次或星期不完整")
    times = set(result.demand_event_time)
    if times != set(SERVICE_EVENT_TIMES):
        raise DemandDataValidationError("基准预测时刻数不正确")
    keys = {
        event_key(w, d, t)
        for w in EXPECTED_WEEKS
        for d in EXPECTED_WEEKDAYS
        for t in times
    }
    actual = {
        event_key(int(row.week), int(row.day_of_week), str(row.demand_event_time))
        for row in result.itertuples()
    }
    if actual != keys or set(result.station_id) != set(station_names):
        raise DemandDataValidationError("基准预测事件或站点集合不完整")
    groups = result.groupby(list(EVENT_KEY_COLUMNS)).station_id
    if not groups.nunique().eq(len(station_names)).all():
        raise DemandDataValidationError("基准预测存在缺站事件")
    return result


def build_deterministic_dataset(
    frame: pd.DataFrame,
    station_names: dict[str, str],
    coverage: pd.DataFrame | None = None,
) -> dict[str, Any]:
    ordered = frame.sort_values([*EVENT_KEY_COLUMNS, "station_id"])
    events = {}
    for (week, day, event_time), group in ordered.groupby(
        list(EVENT_KEY_COLUMNS), sort=True
    ):
        events[event_key(int(week), int(day), str(event_time))] = [
            {
                "station_id": str(row.station_id),
                "station_name": station_names[str(row.station_id)],
                "expected_boarding_count": float(row.expected_boarding_count),
                "predicted_boarding_count": int(row.predicted_boarding_count),
            }
            for row in group.itertuples(index=False)
        ]
    if coverage is not None:
        coverage = coverage.copy()
        if coverage.duplicated(list(PRIMARY_KEY_COLUMNS)).any():
            raise DemandDataValidationError("覆盖数据主键重复")
        lookup = coverage.set_index(list(PRIMARY_KEY_COLUMNS)).to_dict("index")
        if set(lookup) != set(frame.set_index(list(PRIMARY_KEY_COLUMNS)).index):
            raise DemandDataValidationError("覆盖数据与需求网格不一致")
        for key, records in events.items():
            w, d, t = key.split("|", 2)
            for record in records:
                row = lookup[(int(w), int(d), t, record["station_id"])]
                validate_record(row)
                if (
                    abs(
                        row["expected_boarding_count"]
                        - record["expected_boarding_count"]
                    )
                    > 1e-8
                    or row["predicted_boarding_count"]
                    != record["predicted_boarding_count"]
                ):
                    raise DemandDataValidationError("覆盖数据与潜在需求不一致")
                record.update(row)
                record["effective_expected"] = (
                    row["direct_expected"] + row["uncovered_expected"]
                )
                record["effective_predicted"] = (
                    row["direct_predicted"] + row["uncovered_predicted"]
                )
    first = next(iter(events)).split("|", 2)
    return {
        "schema_version": 3 if coverage is not None else 2,
        "metadata": {
            "demand_basis": "deterministic",
            "weeks": list(EXPECTED_WEEKS),
            "weekdays": list(EXPECTED_WEEKDAYS),
            "event_times": sorted(
                str(value) for value in frame.demand_event_time.unique()
            ),
            "station_ids": sorted(station_names),
            "record_count": len(frame),
            "event_count": len(events),
            "global_max_expected_boarding_count": max(
                record.get("effective_expected", record["expected_boarding_count"])
                for records in events.values()
                for record in records
            ),
            "default_event": {
                "week": int(first[0]),
                "day_of_week": int(first[1]),
                "demand_event_time": first[2],
            },
        },
        "events": events,
    }


def validate_deterministic_dataset(dataset: Any, station_names: dict[str, str]) -> None:
    if not isinstance(dataset, dict) or dataset.get("schema_version") not in (2, 3):
        raise DemandDataValidationError("确定性需求 JSON 版本必须为2")
    metadata, events = dataset.get("metadata"), dataset.get("events")
    if not isinstance(metadata, dict) or not isinstance(events, dict):
        raise DemandDataValidationError("确定性需求 JSON 结构非法")
    if (
        metadata.get("demand_basis") != "deterministic"
        or metadata.get("weekdays") != list(EXPECTED_WEEKDAYS)
    ):
        raise DemandDataValidationError("确定性需求元数据不完整")
    times = metadata.get("event_times")
    if (
        not isinstance(times, list)
        or not any(metadata.get("weeks") == list(weeks) and times == [a for a, _ in windows]
                   for weeks, windows in SUPPORTED_GRIDS)
        or metadata.get("station_ids") != sorted(station_names)
    ):
        raise DemandDataValidationError("确定性需求时刻或站点元数据非法")
    keys = {
        event_key(w, d, t)
        for w in metadata["weeks"]
        for d in EXPECTED_WEEKDAYS
        for t in times
    }
    if (
        set(events) != keys
        or metadata.get("event_count") != len(keys)
        or metadata.get("record_count") != len(keys) * len(station_names)
    ):
        raise DemandDataValidationError("确定性需求网格不完整")
    maximum = 0.0
    for key, records in events.items():
        if not isinstance(records, list) or len(records) != len(station_names):
            raise DemandDataValidationError(f"事件 {key} 缺站")
        ids = set()
        for record in records:
            if (
                not isinstance(record, dict)
                or record.get("station_id") not in station_names
            ):
                raise DemandDataValidationError(f"事件 {key} 存在未知站点")
            station_id = record["station_id"]
            if (
                station_id in ids
                or record.get("station_name") != station_names[station_id]
            ):
                raise DemandDataValidationError(f"事件 {key} 站点重复或名称错误")
            ids.add(station_id)
            expected = record.get("expected_boarding_count")
            predicted = record.get("predicted_boarding_count")
            if (
                isinstance(expected, bool)
                or not isinstance(expected, (int, float))
                or not math.isfinite(expected)
                or expected < 0
                or type(predicted) is not int
                or predicted < 0
            ):
                raise DemandDataValidationError(f"事件 {key} 人数非法")
            if dataset["schema_version"] == 3:
                validate_record(record)
                effective = record["direct_expected"] + record["uncovered_expected"]
                if (
                    not math.isclose(
                        record.get("effective_expected", -1), effective, abs_tol=1e-8
                    )
                    or record.get("effective_predicted")
                    != record["direct_predicted"] + record["uncovered_predicted"]
                ):
                    raise DemandDataValidationError("有效需求不守恒")
                maximum = max(maximum, effective)
            else:
                maximum = max(maximum, expected)
        if ids != set(station_names):
            raise DemandDataValidationError(f"事件 {key} 站点不完整")
    metadata_max = metadata.get("global_max_expected_boarding_count")
    if (
        isinstance(metadata_max, bool)
        or not isinstance(metadata_max, (int, float))
        or not math.isfinite(metadata_max)
        or not math.isclose(metadata_max, maximum, abs_tol=1e-9)
    ):
        raise DemandDataValidationError("确定性需求最大值元数据不一致")
    default = metadata.get("default_event")
    if not isinstance(default, dict):
        raise DemandDataValidationError("确定性需求默认事件非法")
    if (
        event_key(
            default.get("week"),
            default.get("day_of_week"),
            default.get("demand_event_time"),
        )
        not in events
    ):
        raise DemandDataValidationError("确定性需求默认事件不存在")
