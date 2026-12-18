"""调度结果的展示投影；车辆规则复用调度模块。"""

from __future__ import annotations
from typing import Any
import math
import pandas as pd
from campus_traffic.contracts import (
    SERVICE_WINDOWS as PEAK_WINDOWS, SUPPORTED_GRIDS, DAYS_OF_WEEK,
)
from campus_traffic.scheduling.allocation.calculate_service_metrics import (
    metrics,
    validate_record,
)
from campus_traffic.scheduling.models.short_gap_capacity import SHORT_GAP_WINDOWS
from .read_visualization_inputs import event_key

LINE_IDS = (1, 2, 3)
FLOAT_TOLERANCE = 1e-8
_WINDOW_END_BY_START = dict(PEAK_WINDOWS)


class SchedulingMapDataError(ValueError):
    """调度展示契约错误。"""


def build_dataset(
    windows: pd.DataFrame,
    transitions: pd.DataFrame,
    coverage: pd.DataFrame | None = None,
) -> dict[str, Any]:
    windows = _validate_windows(windows)
    transitions = _validate_transitions(transitions)
    transition_by_day = {
        (int(row.week), int(row.day_of_week)): row
        for row in transitions.itertuples(index=False)
    }
    coverage_events = None
    if coverage is not None:
        for record in coverage.to_dict("records"):
            validate_record(record)
        if coverage.duplicated(
            ["week", "day_of_week", "demand_event_time", "station_id"]
        ).any():
            raise SchedulingMapDataError("覆盖数据主键重复")
        coverage_events = coverage.groupby(
            ["week", "day_of_week", "demand_event_time"]
        )[
            ["direct_predicted", "uncovered_predicted", "same_stop_excluded_predicted"]
        ].sum()
        if set(coverage_events.index) != set(
            windows[["week", "day_of_week", "window_start"]].itertuples(
                index=False, name=None
            )
        ):
            raise SchedulingMapDataError("覆盖事件网格不完整")
    events: dict[str, Any] = {}
    for row in windows.itertuples(index=False):
        week, day = int(row.week), int(row.day_of_week)
        lines = []
        for line_id in LINE_IDS:
            lines.append(
                {
                    "line_id": line_id,
                    "route_length_m": float(getattr(row, f"line_{line_id}_length_m")),
                    "demand": float(getattr(row, f"line_{line_id}_demand")),
                    "vehicles": int(getattr(row, f"v6_ga_line_{line_id}_vehicles")),
                    "capacity": float(getattr(row, f"v6_ga_line_{line_id}_capacity")),
                    "served_demand": float(
                        getattr(row, f"v6_ga_line_{line_id}_served_demand")
                    ),
                    "unmet_demand": float(
                        getattr(row, f"v6_ga_line_{line_id}_unmet_demand")
                    ),
                    "baseline_unmet_demand": float(getattr(row, f"line_{line_id}_baseline_unmet_demand")),
                    "fulfillment_rate": float(
                        getattr(row, f"v6_ga_line_{line_id}_fulfillment_rate")
                    ),
                }
            )
        event: dict[str, Any] = {
            "week": week,
            "day_of_week": day,
            "window_start": row.window_start,
            "window_end": row.window_end,
            "total_demand": float(row.total_demand),
            "active_vehicles": int(row.v6_ga_active_vehicles),
            "idle_vehicles": int(row.v6_ga_idle_vehicles),
            "vehicle_hours": float(row.v6_ga_vehicle_hours),
            "exact_vehicle_hours": float(row.v6_exact_vehicle_hours),
            "saved_vehicle_hours": float(row.fleet_limit*row.window_duration_hours-row.v6_ga_vehicle_hours),
            "saving_rate": float(1-row.v6_ga_vehicle_hours/(row.fleet_limit*row.window_duration_hours)),
            "lines": lines,
        }
        short = row.window_start in SHORT_GAP_WINDOWS
        unit = windows.loc[windows.week.eq(week) & windows.day_of_week.eq(day) & windows.window_start.isin(SHORT_GAP_WINDOWS if short else (row.window_start,))]
        gap = float(unit.ga_vehicle_hours_gap.sum())
        event.update(optimization_scope="short_gap_pair" if short else "window", ga_vehicle_hours_gap=gap, is_ga_optimal=abs(gap) <= 1e-10)
        if coverage_events is not None:
            cov = coverage_events.loc[(week, day, row.window_start)]
            event["coverage"] = metrics(
                float(cov.direct_predicted),
                float(cov.uncovered_predicted),
                sum(line["served_demand"] for line in lines),
                sum(line["unmet_demand"] for line in lines),
            )
            event["coverage"]["same_stop_excluded"] = int(
                cov.same_stop_excluded_predicted
            )
        if row.window_start in SHORT_GAP_WINDOWS:
            transition = transition_by_day[(week, day)]
            event["short_gap_transition"] = {
                "from_window_start": SHORT_GAP_WINDOWS[0],
                "from_window_end": _WINDOW_END_BY_START[SHORT_GAP_WINDOWS[0]],
                "to_window_start": SHORT_GAP_WINDOWS[1],
                "to_window_end": _WINDOW_END_BY_START[SHORT_GAP_WINDOWS[1]],
                "gap_start": _WINDOW_END_BY_START[SHORT_GAP_WINDOWS[0]],
                "gap_end": SHORT_GAP_WINDOWS[1],
                "gap_duration_minutes": 10,
                "from_allocation": [
                    int(getattr(transition, f"v6_ga_from_line_{line}_vehicles"))
                    for line in LINE_IDS
                ],
                "to_allocation": [
                    int(getattr(transition, f"v6_ga_to_line_{line}_vehicles"))
                    for line in LINE_IDS
                ],
                "reassigned_vehicles": int(transition.v6_ga_reassigned_vehicles),
                "max_reassigned_vehicles": int(transition.max_reassigned_vehicles),
                "entered_vehicles": int(transition.v6_ga_entered_vehicles),
                "exited_vehicles": int(transition.v6_ga_exited_vehicles),
                "constraint_valid": transition.v6_ga_reassigned_vehicles <= transition.max_reassigned_vehicles,
                "constraint_binding": transition.v6_ga_reassigned_vehicles == transition.max_reassigned_vehicles,
            }
        events[event_key(week, day, row.window_start)] = event
    document = {
        "schema_version": 3,
        "metadata": {
            "model_version": "v6",
            "solution_type": "ga",
            "weeks": sorted(int(value) for value in windows["week"].unique()),
            "weekdays": sorted(int(value) for value in windows["day_of_week"].unique()),
            "windows": [{"start": start, "end": end} for start, end in PEAK_WINDOWS],
            "line_ids": list(LINE_IDS),
            "event_count": len(events),
            "line_record_count": len(events) * len(LINE_IDS),
            "transition_count": len(transitions),
            "fleet_limit": float(windows.iloc[0]["fleet_limit"]),
            "min_vehicles_per_line": float(windows.iloc[0]["min_vehicles_per_line"]),
            "vehicle_capacity": float(windows.iloc[0]["vehicle_capacity"]),
            "average_speed_kmh": float(windows.iloc[0]["average_speed_kmh"]),
            "window_duration_hours": float(windows.iloc[0]["window_duration_hours"]),
            "default_event": {
                "week": int(windows.iloc[0].week),
                "day_of_week": int(windows.iloc[0].day_of_week),
                "window_start": "07:30",
            },
        },
        "events": events,
    }

    validate_dataset(document)
    return document


def _validate_windows(frame):
    if frame.empty or frame.duplicated(["week", "day_of_week", "window_start"]).any():
        raise SchedulingMapDataError("调度窗口为空或主键重复")
    result = frame.copy()
    for name in (
        "week",
        "day_of_week",
        "fleet_limit",
        "min_vehicles_per_line",
        "vehicle_capacity",
        "v6_ga_active_vehicles",
        "v6_ga_idle_vehicles",
        *(f"v6_ga_line_{i}_vehicles" for i in LINE_IDS),
    ):
        if (
            result[name]
            .map(
                lambda value: isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value != int(value)
            )
            .any()
        ):
            raise SchedulingMapDataError("车辆和日期必须为有限整数")
    for name in (
        "fleet_limit",
        "min_vehicles_per_line",
        "vehicle_capacity",
        "average_speed_kmh",
        "window_duration_hours",
    ):
        if result[name].nunique() != 1:
            raise SchedulingMapDataError("窗口参数不一致")
    expected = _WINDOW_END_BY_START
    for row in result.itertuples(index=False):
        if expected.get(row.window_start) != row.window_end:
            raise SchedulingMapDataError("窗口起止时间非法")
    return result.sort_values(
        ["week", "day_of_week", "window_start"], kind="stable"
    ).reset_index(drop=True)


def _validate_transitions(frame):
    if frame.empty or frame.duplicated(["week", "day_of_week"]).any():
        raise SchedulingMapDataError("短间隔记录为空或主键重复")
    constants = {
        "from_window_start": SHORT_GAP_WINDOWS[0],
        "from_window_end": _WINDOW_END_BY_START[SHORT_GAP_WINDOWS[0]],
        "to_window_start": SHORT_GAP_WINDOWS[1],
        "to_window_end": _WINDOW_END_BY_START[SHORT_GAP_WINDOWS[1]],
        "gap_start": _WINDOW_END_BY_START[SHORT_GAP_WINDOWS[0]],
        "gap_end": SHORT_GAP_WINDOWS[1],
        "gap_duration_minutes": 10,
    }
    if any(not frame[name].eq(value).all() for name, value in constants.items()):
        raise SchedulingMapDataError("短间隔时刻非法")
    for name in (
        "max_reassigned_vehicles",
        "v6_ga_reassigned_vehicles",
        "v6_ga_entered_vehicles",
        "v6_ga_exited_vehicles",
        *(
            f"v6_ga_{role}_line_{i}_vehicles"
            for role in ("from", "to")
            for i in LINE_IDS
        ),
    ):
        if (
            frame[name]
            .map(
                lambda value: isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value != int(value)
            )
            .any()
        ):
            raise SchedulingMapDataError("调换车辆必须为整数")
    return frame.sort_values(["week", "day_of_week"], kind="stable").reset_index(
        drop=True
    )


def validate_route_geojson(value):
    from campus_traffic.scheduling.routes.build_route_catalogs import (
        cumulative_lengths,
        GEOJSON_LENGTH_TOLERANCE_M,
    )

    if value.get("type") != "FeatureCollection" or not value.get("features"):
        raise SchedulingMapDataError("线路空间产物非法")
    chains = {line: [] for line in LINE_IDS}
    for feature in value["features"]:
        props = feature["properties"]
        geometry = feature["geometry"]
        line = props["line_id"]
        if line not in chains or geometry["type"] != "LineString":
            raise SchedulingMapDataError("线路或几何类型非法")
        coords = geometry["coordinates"]
        if len(coords) < 2 or any(
            len(c) != 2 or not all(math.isfinite(x) for x in c) for c in coords
        ):
            raise SchedulingMapDataError("线路坐标非法")
        if (
            abs(cumulative_lengths(coords)[-1] - props["segment_length_m"])
            > GEOJSON_LENGTH_TOLERANCE_M
        ):
            raise SchedulingMapDataError("线路几何与长度不符")
        chains[line].append(
            (props["segment_index"], props["from_station_id"], props["to_station_id"])
        )
    for chain in chains.values():
        chain.sort()
        if (
            not chain
            or [x[0] for x in chain] != list(range(1, len(chain) + 1))
            or any(a[2] != b[1] for a, b in zip(chain, chain[1:]))
            or chain[0][1] != chain[-1][2]
        ):
            raise SchedulingMapDataError("线路站点链未连续闭环")
    return value


def validate_dataset(value):
    from campus_traffic.scheduling.scheduling_types import FleetConfig
    from campus_traffic.scheduling.models.flexible_capacity import validate_flexible_allocation as validate_allocation
    from campus_traffic.scheduling.models.flexible_capacity import vehicle_adjustment

    if not isinstance(value, dict) or value.get("schema_version") != 3:
        raise SchedulingMapDataError("调度展示版本非法")
    meta = value["metadata"]
    events = value["events"]
    windows = tuple((w["start"], w["end"]) for w in meta["windows"])
    if (meta.get("weekdays") != list(DAYS_OF_WEEK)
            or not any(meta.get("weeks") == list(weeks) and windows == grid for weeks, grid in SUPPORTED_GRIDS)):
        raise SchedulingMapDataError("调度窗口契约非法")
    fleet = FleetConfig(
        total_vehicles=int(meta["fleet_limit"]),
        min_vehicles_per_line=int(meta["min_vehicles_per_line"]),
        vehicle_capacity=int(meta["vehicle_capacity"]),
    )
    if any(
        meta[n] != int(meta[n])
        for n in ("fleet_limit", "min_vehicles_per_line", "vehicle_capacity")
    ):
        raise SchedulingMapDataError("车辆参数必须为整数")
    if any(
        not isinstance(meta[n], (float, int))
        or not math.isfinite(meta[n])
        or meta[n] <= 0
        for n in ("average_speed_kmh", "window_duration_hours")
    ):
        raise SchedulingMapDataError("运力参数非法")
    weeks, days = meta["weeks"], meta["weekdays"]
    if (
        not weeks
        or not days
        or len(set(weeks)) != len(weeks)
        or len(set(days)) != len(days)
    ):
        raise SchedulingMapDataError("日期元数据非法")
    keys = {event_key(w, d, t) for w in weeks for d in days for t, _ in windows}
    if (
        meta.get("model_version") != "v6"
        or meta["solution_type"] != "ga"
        or meta["line_ids"] != list(LINE_IDS)
        or set(events) != keys
        or meta["event_count"] != len(keys)
        or meta["line_record_count"] != 3 * len(keys)
        or meta["transition_count"] != len(weeks) * len(days)
    ):
        raise SchedulingMapDataError("事件网格或元数据不完整")
    transition_count = 0
    for key, event in events.items():
        if (
            key != event_key(event["week"], event["day_of_week"], event["window_start"])
            or dict(windows).get(event["window_start"]) != event["window_end"]
        ):
            raise SchedulingMapDataError("事件标识或结束时间不符")
        lines = event["lines"]
        if [r["line_id"] for r in lines] != list(LINE_IDS):
            raise SchedulingMapDataError("线路集合非法")
        validate_allocation(tuple(r["vehicles"] for r in lines), fleet)
        for line in lines:
            for name in (
                "route_length_m",
                "demand",
                "capacity",
                "served_demand",
                "unmet_demand",
                "fulfillment_rate",
                "baseline_unmet_demand",
            ):
                n = line[name]
                if (
                    isinstance(n, bool)
                    or not isinstance(n, (int, float))
                    or not math.isfinite(n)
                    or n < 0
                ):
                    raise SchedulingMapDataError("线路指标非法")
            if (
                line["route_length_m"] <= 0
                or line["fulfillment_rate"] > 1
                or line["unmet_demand"] > line["baseline_unmet_demand"] + FLOAT_TOLERANCE
                or not math.isclose(
                    line["served_demand"] + line["unmet_demand"],
                    line["demand"],
                    abs_tol=FLOAT_TOLERANCE,
                    rel_tol=0,
                )
            ):
                raise SchedulingMapDataError("供需指标不守恒")
        served = sum(r["served_demand"] for r in lines)
        unmet = sum(r["unmet_demand"] for r in lines)
        demand = sum(r["demand"] for r in lines)
        full = meta["fleet_limit"]*meta["window_duration_hours"]
        def close(a,b):
            return math.isclose(a,b,abs_tol=FLOAT_TOLERANCE,rel_tol=0)
        short = event["window_start"] in SHORT_GAP_WINDOWS
        starts = SHORT_GAP_WINDOWS if short else (event["window_start"],)
        unit = [events[event_key(event["week"],event["day_of_week"],t)] for t in starts]
        gap = sum(e["vehicle_hours"]-e["exact_vehicle_hours"] for e in unit)
        for name in ("active_vehicles","idle_vehicles","vehicle_hours","exact_vehicle_hours","saved_vehicle_hours","saving_rate","ga_vehicle_hours_gap"):
            n = event[name]
            if isinstance(n,bool) or not isinstance(n,(int,float)) or not math.isfinite(n) or n < -FLOAT_TOLERANCE:
                raise SchedulingMapDataError("V6 投入指标非法")
        if any(event[n] != int(event[n]) for n in ("active_vehicles","idle_vehicles")) or not (
            close(event["active_vehicles"],sum(r["vehicles"] for r in lines))
            and close(event["active_vehicles"]+event["idle_vehicles"],meta["fleet_limit"])
            and close(event["vehicle_hours"],event["active_vehicles"]*meta["window_duration_hours"])
            and close(event["saved_vehicle_hours"],full-event["vehicle_hours"])
            and close(event["saving_rate"],event["saved_vehicle_hours"]/full)
            and close(event["total_demand"],demand)
            and close(event["ga_vehicle_hours_gap"],gap)
            and type(event["is_ga_optimal"]) is bool
            and event["is_ga_optimal"] == (abs(gap) <= 1e-10)
            and event["optimization_scope"] == ("short_gap_pair" if short else "window")
        ):
            raise SchedulingMapDataError("V6 投入、待命或优化单元不守恒")
        for line in lines:
            capacity = fleet.vehicle_capacity*line["vehicles"]*meta["window_duration_hours"]*meta["average_speed_kmh"]/(line["route_length_m"]/1000)
            if not (close(line["capacity"],capacity) and close(line["served_demand"],min(line["demand"],capacity)) and close(line["unmet_demand"],max(0,line["demand"]-capacity))):
                raise SchedulingMapDataError("线路容量与服务指标不一致")
        if "coverage" in event:
            cov = event["coverage"]
            calculated = metrics(
                cov["direct_demand"], cov["uncovered_demand"], served, unmet
            )
            if (
                not math.isclose(
                    cov["direct_demand"], demand, abs_tol=FLOAT_TOLERANCE, rel_tol=0
                )
                or not isinstance(cov["same_stop_excluded"], (int, float))
                or not math.isfinite(cov["same_stop_excluded"])
                or cov["same_stop_excluded"] != int(cov["same_stop_excluded"])
                or cov["same_stop_excluded"] < 0
                or any(
                    not math.isclose(cov[n], x, abs_tol=FLOAT_TOLERANCE, rel_tol=0)
                    for n, x in calculated.items()
                )
            ):
                raise SchedulingMapDataError("覆盖指标不一致")
        transition = event.get("short_gap_transition")
        if event["window_start"] in SHORT_GAP_WINDOWS:
            if not transition:
                raise SchedulingMapDataError("缺少短间隔记录")
            transition_count += 1
            before = validate_allocation(tuple(transition["from_allocation"]), fleet)
            after = validate_allocation(tuple(transition["to_allocation"]), fleet)
            moved, entered, exited = vehicle_adjustment(before, after)
            limit = transition["max_reassigned_vehicles"]
            if (
                type(limit) is not int
                or limit < 0
                or moved != transition["reassigned_vehicles"]
                or entered != transition["entered_vehicles"]
                or exited != transition["exited_vehicles"]
                or moved > limit
                or transition["constraint_valid"] is not True
                or transition["constraint_binding"] != (moved == limit)
            ):
                raise SchedulingMapDataError("短间隔约束非法")
            for role, t in zip(("from", "to"), SHORT_GAP_WINDOWS):
                other = events[event_key(event["week"], event["day_of_week"], t)]
                if tuple(r["vehicles"] for r in other["lines"]) != tuple(
                    transition[role + "_allocation"]
                ):
                    raise SchedulingMapDataError("调换记录与方案不一致")
            other = events[
                event_key(
                    event["week"],
                    event["day_of_week"],
                    SHORT_GAP_WINDOWS[1] if event["window_start"] == SHORT_GAP_WINDOWS[0] else SHORT_GAP_WINDOWS[0],
                )
            ]
            if other.get("short_gap_transition") != transition:
                raise SchedulingMapDataError("相邻窗口调换记录不一致")
        elif transition is not None:
            raise SchedulingMapDataError("非短间隔窗口含调换记录")
    if transition_count != meta["transition_count"] * 2:
        raise SchedulingMapDataError("短间隔数量不符")
    default = meta["default_event"]
    if (
        event_key(default["week"], default["day_of_week"], default["window_start"])
        not in events
    ):
        raise SchedulingMapDataError("默认事件非法")
    return value
