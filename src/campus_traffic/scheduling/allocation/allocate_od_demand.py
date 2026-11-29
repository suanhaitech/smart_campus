"""按有向闭环的 OD 直达可达性分配需求。"""

from __future__ import annotations
from campus_traffic.file_io import filesystem_path

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from campus_traffic.contracts import GRID_KEY_COLUMNS

KEY = list(GRID_KEY_COLUMNS)
OD_KEY = [*KEY[:3], "origin_id", "destination_id", "flow_type"]
from .calculate_service_metrics import STATUSES, validate_record


def directed_paths(segments: pd.DataFrame) -> dict[tuple[str, str], dict[int, tuple]]:
    required = {
        "line_id",
        "segment_index",
        "from_station_id",
        "to_station_id",
        "segment_length_m",
    }
    if not required.issubset(segments) or set(segments.line_id) != {1, 2, 3}:
        raise ValueError("有序线路区段必须完整包含三条线路")
    paths: dict[tuple[str, str], dict[int, tuple]] = {}
    for line, group in segments.groupby("line_id", sort=True):
        rows = list(group.sort_values("segment_index").itertuples(index=False))
        n = len(rows)
        if [r.segment_index for r in rows] != list(range(1, n + 1)):
            raise ValueError("线路区段序号不连续或重复")
        if any(
            r.to_station_id != rows[(i + 1) % n].from_station_id
            for i, r in enumerate(rows)
        ):
            raise ValueError("线路区段链不连续或未闭环")
        if any(
            not math.isfinite(r.segment_length_m) or r.segment_length_m <= 0
            for r in rows
        ):
            raise ValueError("线路区段长度非法")
        for start, first in enumerate(rows):
            distance = 0.0
            traversed = []
            for step in range(n):
                edge = rows[(start + step) % n]
                distance += edge.segment_length_m
                traversed.append(str(edge.segment_index))
                if first.from_station_id == edge.to_station_id:
                    continue
                pair = (first.from_station_id, edge.to_station_id)
                candidate = (
                    distance,
                    start + 1,
                    edge.segment_index % n + 1,
                    "|".join(traversed),
                )
                by_line = paths.setdefault(pair, {})
                if int(line) not in by_line or candidate < by_line[int(line)]:
                    by_line[int(line)] = candidate
    return paths


def allocate_od(
    base: pd.DataFrame,
    od: pd.DataFrame,
    segments: pd.DataFrame,
    station_catalog: Path,
    service_mapping: pd.DataFrame | None = None,
):
    required = {
        *OD_KEY,
        "origin_station_id",
        "destination_station_id",
        "expected_boarding_count",
        "predicted_boarding_count",
    }
    if (
        not required.issubset(od)
        or od[list(required)].isna().any().any()
        or od.duplicated(OD_KEY).any()
    ):
        raise ValueError("OD 表字段缺失、含空值或主键重复")
    for name in (
        "week",
        "day_of_week",
        "expected_boarding_count",
        "predicted_boarding_count",
    ):
        od[name] = pd.to_numeric(od[name], errors="raise")
        if not np.isfinite(od[name]).all() or od[name].lt(0).any():
            raise ValueError(f"OD {name} 必须为非负有限数")
    if any(
        od[name].mod(1).ne(0).any()
        for name in ("week", "day_of_week", "predicted_boarding_count")
    ):
        raise ValueError("OD 周、星期和预测人数必须为整数")
    document = json.loads(filesystem_path(station_catalog).read_text(encoding="utf-8-sig"))
    mapping = {}
    stop_ids = set()
    for feature in document["features"]:
        props = feature["properties"]
        stop = props["stop_id"]
        if stop in stop_ids:
            raise ValueError("站点编号重复")
        stop_ids.add(stop)
        for location in props.get("served_locations", []):
            location_id = location["location_id"]
            if location_id in mapping:
                raise ValueError("地点对应多个或重复站点")
            mapping[location_id] = stop
    for role in ("origin", "destination"):
        mapped = od[f"{role}_id"].map(mapping)
        if mapped.isna().any() or not mapped.eq(od[f"{role}_station_id"]).all():
            raise ValueError(f"OD {role} 地点缺少唯一站点映射或与目录不一致")
    if (
        not set(segments.from_station_id)
        .union(segments.to_station_id)
        .issubset(stop_ids)
    ):
        raise ValueError("线路区段引用未知站点")
    if service_mapping is not None:
        expected_pairs = set(
            service_mapping[["station_id", "line_id"]].itertuples(
                index=False, name=None
            )
        )
        actual_pairs = {
            (stop, row.line_id)
            for row in segments.itertuples(index=False)
            for stop in (row.from_station_id, row.to_station_id)
        }
        if actual_pairs != expected_pairs:
            raise ValueError("有序线路区段与站点服务映射不一致")
    od = od.copy()
    od["station_id"] = od.origin_station_id
    observed = od.groupby(KEY)[
        ["expected_boarding_count", "predicted_boarding_count"]
    ].sum()
    expected = base.set_index(KEY)[
        ["expected_boarding_count", "predicted_boarding_count"]
    ]
    if not observed.index.isin(expected.index).all():
        raise ValueError("OD 存在不属于站点网格的记录")
    if not np.allclose(
        observed.reindex(expected.index, fill_value=0), expected, atol=1e-8, rtol=1e-12
    ):
        raise ValueError("OD 期望或预测人数与站点基准不守恒")
    paths = directed_paths(segments)
    audits = []
    statuses = []
    for row in od.sort_values(OD_KEY, kind="stable").to_dict("records"):
        pair = (row["origin_station_id"], row["destination_station_id"])
        candidates = paths.get(pair, {}) if pair[0] != pair[1] else {}
        status = (
            "same_stop_excluded"
            if pair[0] == pair[1]
            else ("direct" if candidates else "uncovered")
        )
        statuses.append(
            {
                **{k: row[k] for k in KEY},
                "status": status,
                "expected": row["expected_boarding_count"],
                "predicted": row["predicted_boarding_count"],
            }
        )
        for line in sorted(candidates) or [None]:
            path = candidates.get(line)
            weight = 1 / len(candidates) if candidates else 0.0
            audits.append(
                {
                    **{
                        k: row[k]
                        for k in [
                            *OD_KEY,
                            "origin_station_id",
                            "destination_station_id",
                        ]
                    },
                    "status": status,
                    "candidate_lines": "|".join(map(str, sorted(candidates))),
                    "candidate_line_count": len(candidates),
                    "line_id": line,
                    "weight": weight,
                    "od_predicted_demand": row["predicted_boarding_count"],
                    "allocated_demand": row["predicted_boarding_count"] * weight,
                    "allocated_expected_demand": row["expected_boarding_count"]
                    * weight,
                    "path_distance_m": path[0] if path else 0.0,
                    "from_sequence": path[1] if path else None,
                    "to_sequence": path[2] if path else None,
                    "segment_indices": path[3] if path else "",
                }
            )
    audit = pd.DataFrame(audits)
    classified = pd.DataFrame(statuses)
    coverage = base.copy()
    for status in STATUSES:
        part = (
            classified.loc[classified.status.eq(status)]
            .groupby(KEY)[["expected", "predicted"]]
            .sum()
        )
        for metric in ("expected", "predicted"):
            values = (
                part[metric]
                .reindex(pd.MultiIndex.from_frame(coverage[KEY]), fill_value=0)
                .to_numpy()
            )
            coverage[f"{status}_{metric}"] = (
                values.astype("int64") if metric == "predicted" else values
            )
    for metric, original in (
        ("expected", "expected_boarding_count"),
        ("predicted", "predicted_boarding_count"),
    ):
        if not np.allclose(
            coverage[[f"{s}_{metric}" for s in STATUSES]].sum(axis=1),
            coverage[original],
            atol=1e-8,
        ):
            raise ValueError("直达、未覆盖、同站需求分解不守恒")
    for record in coverage.to_dict("records"):
        validate_record(record)
    direct = (
        audit.loc[audit.status.eq("direct")]
        .groupby([*KEY[:3], "line_id"])
        .allocated_demand.sum()
    )
    events = base[KEY[:3]].drop_duplicates()
    grid = events.merge(pd.DataFrame({"line_id": [1, 2, 3]}), how="cross")
    grid["predicted_demand"] = direct.reindex(
        pd.MultiIndex.from_frame(grid[[*KEY[:3], "line_id"]]), fill_value=0
    ).to_numpy()
    return (
        audit,
        coverage,
        grid.sort_values([*KEY[:3], "line_id"]).reset_index(drop=True),
    )
