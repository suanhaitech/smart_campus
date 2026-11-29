from __future__ import annotations
import numpy as np
import pandas as pd



def build_od_base(od: pd.DataFrame, mapping: dict[str, str], base: pd.DataFrame | None = None) -> pd.DataFrame:
    keys = ["week", "day_of_week", "demand_event_time", "station_id"]
    order = [*keys, "origin_id", "destination_id", "flow_type"]
    result = od.sort_values(order, kind="stable").reset_index(drop=True).copy()
    if result.duplicated([*keys[:3], "origin_id", "destination_id", "flow_type"]).any():
        raise ValueError("OD 需求主键重复")
    result["destination_station_id"] = result.destination_id.map(mapping)
    if result.destination_station_id.isna().any():
        missing = sorted(result.loc[result.destination_station_id.isna(), "destination_id"].unique())
        raise ValueError(f"OD 目的地缺少站点映射：{missing}")
    result["origin_station_id"] = result.station_id
    result["_floor"] = np.floor(result.expected_boarding_count).astype("int64")
    result["_fraction"] = result.expected_boarding_count - result._floor
    groups = result.groupby(keys, sort=False)
    if base is None:
        target = np.floor(groups.expected_boarding_count.transform("sum") + 0.5).astype("int64")
    else:
        # 复用站点实际取整结果，保持其浮点求和顺序。
        target = pd.Series(base.set_index(keys).predicted_boarding_count.reindex(
            pd.MultiIndex.from_frame(result[keys])).to_numpy(), index=result.index)
    remaining = target - groups["_floor"].transform("sum")
    if target.isna().any() or remaining.lt(0).any() or remaining.gt(groups["_floor"].transform("size")).any():
        raise ValueError("OD 与站点取整人数不兼容")
    ranked = result.sort_values([*keys, "_fraction", "origin_id", "destination_id", "flow_type"],
                                ascending=[True] * len(keys) + [False, True, True, True], kind="stable")
    rank = ranked.groupby(keys, sort=False).cumcount().reindex(result.index)
    result["predicted_boarding_count"] = result._floor + rank.lt(remaining).astype("int64")
    return result[[*keys[:3], "origin_id", "destination_id", "origin_station_id", "destination_station_id",
                   "flow_type", "student_count", "boarding_probability", "expected_boarding_count", "predicted_boarding_count"]]
