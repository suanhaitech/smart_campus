"""站点需求展示投影，保留确定性及历史统计格式。"""

from __future__ import annotations
import math
from typing import Any
import pandas as pd
from campus_traffic.contracts import (
    WEEKS as EXPECTED_WEEKS,
    DAYS_OF_WEEK as EXPECTED_WEEKDAYS,
    DEMAND_EVENT_TIMES as SERVICE_EVENT_TIMES,
    LEGACY_SERVICE_WINDOWS,
)
from campus_traffic.scheduling.allocation.calculate_service_metrics import (
    validate_record,
)
from .read_visualization_inputs import event_key

LEGACY_EVENT_TIMES = tuple(start for start, _ in LEGACY_SERVICE_WINDOWS)
EXPECTED_EVENT_TIME_COUNT = len(LEGACY_EVENT_TIMES)
EXPECTED_EVENT_COUNT = (
    len(EXPECTED_WEEKS) * len(EXPECTED_WEEKDAYS) * EXPECTED_EVENT_TIME_COUNT
)
DETERMINISTIC_EVENT_COUNT = (
    len(EXPECTED_WEEKS) * len(EXPECTED_WEEKDAYS) * len(SERVICE_EVENT_TIMES)
)
EXPECTED_SIMULATION_COUNT = 100
SCHEMA_VERSION = 1
EVENT_KEY_COLUMNS = ("week", "day_of_week", "demand_event_time")
PRIMARY_KEY_COLUMNS = (*EVENT_KEY_COLUMNS, "station_id")
DEMAND_COLUMNS = ("mean_demand", "p05_demand", "p50_demand", "p95_demand")
REQUIRED_COLUMNS = (
    *PRIMARY_KEY_COLUMNS,
    "station_name",
    *DEMAND_COLUMNS,
    "simulation_count",
)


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


def normalize_source(
    frame: pd.DataFrame,
    station_names: dict[str, str],
    expected_simulations: int = EXPECTED_SIMULATION_COUNT,
) -> pd.DataFrame:
    if expected_simulations < 1:
        raise DemandDataValidationError("预期仿真次数必须为正整数")
    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        raise DemandDataValidationError("正式统计表缺少字段：" + "、".join(missing))
    result = frame.loc[:, list(REQUIRED_COLUMNS)].copy()
    expected_record_count = EXPECTED_EVENT_COUNT * len(station_names)
    if len(result) != expected_record_count:
        raise DemandDataValidationError(
            f"正式统计表必须包含 {expected_record_count} 条记录，实际为 {len(result)}"
        )

    for column in ("demand_event_time", "station_id", "station_name"):
        result[column] = result[column].fillna("").astype(str).str.strip()
        if bool(result[column].eq("").any()):
            raise DemandDataValidationError(f"字段 {column} 不允许为空")

    result["week"] = _require_integer(result, "week")
    result["day_of_week"] = _require_integer(result, "day_of_week")
    result["simulation_count"] = _require_integer(result, "simulation_count")
    for column in DEMAND_COLUMNS:
        values = pd.to_numeric(result[column], errors="coerce")
        invalid = values.isna() | ~np_isfinite(values) | values.lt(0)
        if bool(invalid.any()):
            raise DemandDataValidationError(
                f"字段 {column} 存在 {int(invalid.sum())} 条空值、非有限值或负数"
            )
        result[column] = values.astype("float64")

    if tuple(sorted(result["week"].unique())) != EXPECTED_WEEKS:
        raise DemandDataValidationError("week 必须完整覆盖第1周至第18周")
    if tuple(sorted(result["day_of_week"].unique())) != EXPECTED_WEEKDAYS:
        raise DemandDataValidationError("day_of_week 必须完整覆盖星期一至星期五")
    event_times = tuple(sorted(result["demand_event_time"].unique()))
    if len(event_times) != EXPECTED_EVENT_TIME_COUNT:
        raise DemandDataValidationError(
            f"需求事件时刻必须有 {EXPECTED_EVENT_TIME_COUNT} 个，实际为 {len(event_times)}"
        )
    if not result["simulation_count"].eq(expected_simulations).all():
        raise DemandDataValidationError(
            f"所有 simulation_count 必须为 {expected_simulations}"
        )
    if bool(result.duplicated(list(PRIMARY_KEY_COLUMNS)).any()):
        raise DemandDataValidationError("正式统计表存在重复的事件×站点主键")

    source_station_ids = set(result["station_id"])
    if source_station_ids != set(station_names):
        missing_ids = sorted(set(station_names) - source_station_ids)
        unknown_ids = sorted(source_station_ids - set(station_names))
        raise DemandDataValidationError(
            "需求站点与地图站点不一致；"
            f"缺少={missing_ids or '无'}；未知={unknown_ids or '无'}"
        )
    name_mismatch = result.loc[
        result.apply(
            lambda row: station_names.get(str(row["station_id"]))
            != str(row["station_name"]),
            axis=1,
        )
    ]
    if not name_mismatch.empty:
        sample = name_mismatch.iloc[0]
        raise DemandDataValidationError(
            f"站点 {sample['station_id']} 名称不一致：统计表={sample['station_name']}，"
            f"地图={station_names.get(str(sample['station_id']))}"
        )

    invalid_quantiles = ~(
        result["p05_demand"].le(result["p50_demand"])
        & result["p50_demand"].le(result["p95_demand"])
    )
    if bool(invalid_quantiles.any()):
        raise DemandDataValidationError(
            f"存在 {int(invalid_quantiles.sum())} 条不满足 p05≤p50≤p95 的记录"
        )

    event_groups = result.groupby(list(EVENT_KEY_COLUMNS), sort=False)
    if len(event_groups) != EXPECTED_EVENT_COUNT:
        raise DemandDataValidationError(
            f"必须包含 {EXPECTED_EVENT_COUNT} 个需求事件，实际为 {len(event_groups)}"
        )
    invalid_events = [
        event
        for event, group in event_groups
        if len(group) != len(station_names)
        or group["station_id"].nunique() != len(station_names)
        or set(group["station_id"]) != set(station_names)
    ]
    if invalid_events:
        raise DemandDataValidationError(
            f"存在 {len(invalid_events)} 个未完整包含全部站点的事件，首个为 {invalid_events[0]}"
        )
    return result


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
        or metadata.get("weeks") != list(EXPECTED_WEEKS)
        or metadata.get("weekdays") != list(EXPECTED_WEEKDAYS)
    ):
        raise DemandDataValidationError("确定性需求元数据不完整")
    times = metadata.get("event_times")
    if (
        not isinstance(times, list)
        or tuple(times) not in (SERVICE_EVENT_TIMES, LEGACY_EVENT_TIMES)
        or metadata.get("station_ids") != sorted(station_names)
    ):
        raise DemandDataValidationError("确定性需求时刻或站点元数据非法")
    keys = {
        event_key(w, d, t)
        for w in EXPECTED_WEEKS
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


def build_dataset(
    frame: pd.DataFrame,
    station_names: dict[str, str],
    expected_simulations: int = EXPECTED_SIMULATION_COUNT,
) -> dict[str, Any]:
    weeks = sorted(int(value) for value in frame["week"].unique())
    weekdays = sorted(int(value) for value in frame["day_of_week"].unique())
    event_times = sorted(str(value) for value in frame["demand_event_time"].unique())
    station_ids = sorted(station_names)
    events: dict[str, list[dict[str, Any]]] = {}
    ordered = frame.sort_values([*EVENT_KEY_COLUMNS, "station_id"])
    for (week, day, event_time), group in ordered.groupby(
        list(EVENT_KEY_COLUMNS), sort=True
    ):
        events[event_key(int(week), int(day), str(event_time))] = [
            {
                "station_id": str(row.station_id),
                "station_name": str(row.station_name),
                "mean_demand": float(row.mean_demand),
                "p05_demand": float(row.p05_demand),
                "p50_demand": float(row.p50_demand),
                "p95_demand": float(row.p95_demand),
                "simulation_count": int(row.simulation_count),
            }
            for row in group.itertuples(index=False)
        ]
    first_event = next(iter(events))
    first_week, first_day, first_time = first_event.split("|", maxsplit=2)
    return {
        "schema_version": SCHEMA_VERSION,
        "metadata": {
            "weeks": weeks,
            "weekdays": weekdays,
            "event_times": event_times,
            "station_ids": station_ids,
            "record_count": len(frame),
            "event_count": len(events),
            "simulation_count": expected_simulations,
            "global_max_mean_demand": float(frame["mean_demand"].max()),
            "default_event": {
                "week": int(first_week),
                "day_of_week": int(first_day),
                "demand_event_time": first_time,
            },
        },
        "events": events,
    }


def validate_dataset(
    dataset: Any,
    station_names: dict[str, str],
    expected_simulations: int = EXPECTED_SIMULATION_COUNT,
) -> None:
    if expected_simulations < 1:
        raise DemandDataValidationError("预期仿真次数必须为正整数")
    if not isinstance(dataset, dict) or dataset.get("schema_version") != SCHEMA_VERSION:
        raise DemandDataValidationError("需求 JSON schema_version 非法")
    metadata = dataset.get("metadata")
    events = dataset.get("events")
    if not isinstance(metadata, dict) or not isinstance(events, dict):
        raise DemandDataValidationError("需求 JSON 缺少 metadata 或 events 对象")
    if metadata.get("weeks") != list(EXPECTED_WEEKS):
        raise DemandDataValidationError("需求 JSON 周次元数据不完整")
    if metadata.get("weekdays") != list(EXPECTED_WEEKDAYS):
        raise DemandDataValidationError("需求 JSON 星期元数据不完整")
    event_times = metadata.get("event_times")
    if (
        not isinstance(event_times, list)
        or len(event_times) != EXPECTED_EVENT_TIME_COUNT
    ):
        raise DemandDataValidationError(
            f"需求 JSON 必须包含{EXPECTED_EVENT_TIME_COUNT}个事件时刻"
        )
    if metadata.get("station_ids") != sorted(station_names):
        raise DemandDataValidationError("需求 JSON 站点ID与地图站点不一致")
    if metadata.get("record_count") != EXPECTED_EVENT_COUNT * len(station_names):
        raise DemandDataValidationError("需求 JSON record_count 与站点目录不一致")
    if (
        metadata.get("event_count") != EXPECTED_EVENT_COUNT
        or len(events) != EXPECTED_EVENT_COUNT
    ):
        raise DemandDataValidationError(
            f"需求 JSON 必须包含{EXPECTED_EVENT_COUNT}个事件"
        )
    if metadata.get("simulation_count") != expected_simulations:
        raise DemandDataValidationError(
            f"需求 JSON simulation_count 必须为{expected_simulations}"
        )

    expected_keys = {
        event_key(week, day, str(event_time))
        for week in EXPECTED_WEEKS
        for day in EXPECTED_WEEKDAYS
        for event_time in event_times
    }
    if set(events) != expected_keys:
        raise DemandDataValidationError("需求 JSON 事件键不完整或包含未知组合")
    observed_max = 0.0
    for key, records in events.items():
        if not isinstance(records, list) or len(records) != len(station_names):
            raise DemandDataValidationError(f"事件 {key} 必须包含全部站点记录")
        ids: set[str] = set()
        for record in records:
            if not isinstance(record, dict):
                raise DemandDataValidationError(f"事件 {key} 包含非对象站点记录")
            station_id = record.get("station_id")
            if station_id in ids:
                raise DemandDataValidationError(f"事件 {key} 存在重复站点 {station_id}")
            ids.add(station_id)
            if station_id not in station_names:
                raise DemandDataValidationError(f"事件 {key} 包含未知站点 {station_id}")
            if record.get("station_name") != station_names[station_id]:
                raise DemandDataValidationError(
                    f"事件 {key} 的站点 {station_id} 名称不一致"
                )
            if record.get("simulation_count") != expected_simulations:
                raise DemandDataValidationError(
                    f"事件 {key} 的 simulation_count 不是{expected_simulations}"
                )
            metrics: list[float] = []
            for column in DEMAND_COLUMNS:
                value = record.get(column)
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise DemandDataValidationError(f"事件 {key} 的 {column} 不是数值")
                number = float(value)
                if not math.isfinite(number) or number < 0:
                    raise DemandDataValidationError(f"事件 {key} 的 {column} 非法")
                metrics.append(number)
            if not metrics[1] <= metrics[2] <= metrics[3]:
                raise DemandDataValidationError(f"事件 {key} 的分位数顺序非法")
            observed_max = max(observed_max, metrics[0])
        if ids != set(station_names):
            raise DemandDataValidationError(f"事件 {key} 未完整包含地图需求站点")
    metadata_max = metadata.get("global_max_mean_demand")
    if not isinstance(metadata_max, (int, float)) or not math.isclose(
        float(metadata_max), observed_max, rel_tol=0.0, abs_tol=1e-9
    ):
        raise DemandDataValidationError("需求 JSON 全局最大需求元数据与记录不一致")
    default_event = metadata.get("default_event")
    if (
        not isinstance(default_event, dict)
        or event_key(
            default_event.get("week"),
            default_event.get("day_of_week"),
            str(default_event.get("demand_event_time", "")),
        )
        not in events
    ):
        raise DemandDataValidationError("需求 JSON 默认事件不存在")
