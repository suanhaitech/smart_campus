"""读取显式产物并执行调度输入结构校验。"""

from __future__ import annotations
from campus_traffic.file_io import filesystem_path
import json
import math
from pathlib import Path
import pandas as pd
from .scheduling_types import SchedulingError
from campus_traffic.contracts import SERVICE_WINDOWS as PEAK_WINDOWS

KEY_COLUMNS = ("week", "day_of_week")
DEMAND_COLUMNS = ("line_1_demand", "line_2_demand", "line_3_demand")
INPUT_COLUMNS = (*KEY_COLUMNS, *DEMAND_COLUMNS, "total_demand")
TIME_DEMAND_COLUMNS = (*KEY_COLUMNS, "demand_event_time", "line_id", "predicted_demand")


def load_route_lengths(path: Path) -> tuple[float, float, float]:
    if not filesystem_path(path).is_file():
        raise SchedulingError(f"线路长度文件不存在：{path}")
    frame = pd.read_csv(filesystem_path(path), encoding="utf-8-sig")
    required = ("line_id", "route_length_m")
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise SchedulingError(f"线路长度文件缺少字段：{missing}")
    frame = frame.loc[:, list(required)].copy()
    for column in required:
        values = pd.to_numeric(frame[column], errors="coerce")
        if bool(values.isna().any()) or not bool(values.map(math.isfinite).all()):
            raise SchedulingError(f"线路长度字段 {column} 存在非数值或非有限值")
        frame[column] = values
    if bool(frame["line_id"].mod(1).ne(0).any()):
        raise SchedulingError("线路编号必须为整数")
    frame["line_id"] = frame["line_id"].astype("int64")
    if bool(frame["line_id"].duplicated().any()):
        raise SchedulingError("线路长度文件存在重复 line_id")
    actual_ids = tuple(sorted((int(value) for value in frame["line_id"])))
    if actual_ids != (1, 2, 3):
        raise SchedulingError(f"线路长度必须恰好包含线路 1、2、3，实际为 {actual_ids}")
    if bool(frame["route_length_m"].le(0).any()):
        raise SchedulingError("线路长度必须大于 0")
    ordered = frame.sort_values("line_id", kind="stable")
    return tuple((float(value) for value in ordered["route_length_m"]))


def load_time_demand(path: Path) -> pd.DataFrame:
    if not filesystem_path(path).is_file():
        raise SchedulingError(f"分时线路需求文件不存在：{path}")
    frame = pd.read_csv(filesystem_path(path), encoding="utf-8-sig", dtype={"demand_event_time": str})
    missing = [column for column in TIME_DEMAND_COLUMNS if column not in frame.columns]
    if missing:
        raise SchedulingError(f"分时线路需求缺少字段：{missing}")
    frame = frame.loc[:, list(TIME_DEMAND_COLUMNS)].copy()
    if frame.empty:
        raise SchedulingError("分时线路需求不能为空")
    frame["demand_event_time"] = frame["demand_event_time"].str.strip()
    for column in ("week", "day_of_week", "line_id", "predicted_demand"):
        values = pd.to_numeric(frame[column], errors="coerce")
        if bool(values.isna().any()) or not bool(values.map(math.isfinite).all()):
            raise SchedulingError(f"分时线路需求字段 {column} 存在非数值或非有限值")
        frame[column] = values
    for column in ("week", "day_of_week", "line_id"):
        if bool(frame[column].mod(1).ne(0).any()):
            raise SchedulingError(f"分时线路需求字段 {column} 必须为整数")
        frame[column] = frame[column].astype("int64")
    if bool(frame["predicted_demand"].lt(0).any()):
        raise SchedulingError("分时线路需求不能为负数")
    key = [*KEY_COLUMNS, "demand_event_time", "line_id"]
    if bool(frame.duplicated(key).any()):
        raise SchedulingError("分时线路需求存在重复的日期—窗口—线路记录")
    from campus_traffic.contracts import WEEKS, DAYS_OF_WEEK
    if set(zip(frame.week, frame.day_of_week)) != {(w, d) for w in WEEKS for d in DAYS_OF_WEEK}:
        raise SchedulingError("分时线路需求未覆盖完整学期")
    expected_times = {start for start, _ in PEAK_WINDOWS}
    expected_lines = {1, 2, 3}
    for (week, day), group in frame.groupby(list(KEY_COLUMNS), sort=False):
        actual_times = set(group["demand_event_time"])
        actual_lines = set(group["line_id"])
        if (
            actual_times != expected_times
            or actual_lines != expected_lines
            or len(group) != len(PEAK_WINDOWS) * 3
        ):
            raise SchedulingError(
                f"week={week}, day_of_week={day} 必须恰好包含{len(PEAK_WINDOWS)}个窗口和3条线路"
            )
    time_order = {start: index for index, (start, _) in enumerate(PEAK_WINDOWS)}
    frame["_time_order"] = frame["demand_event_time"].map(time_order)
    return (
        frame.sort_values([*KEY_COLUMNS, "_time_order", "line_id"], kind="stable")
        .drop(columns="_time_order")
        .reset_index(drop=True)
    )


def read_spatial_catalogs(directory):
    from .routes.build_route_catalogs import (
        RoadEdge,
        RouteMetricError,
        cumulative_lengths,
        haversine_distance_m,
        ROAD_ENDPOINT_TOLERANCE_M,
    )

    def read(name):
        return json.loads((filesystem_path(directory / name)).read_text(encoding="utf-8-sig"))[
            "features"
        ]

    stops = read("xiaobai-stops.geojson")
    stations = pd.DataFrame(
        [
            {
                "station_id": f["properties"]["stop_id"],
                "station_name": f["properties"]["stop_name"],
            }
            for f in stops
        ]
    )
    if (
        stations.empty
        or stations.isna().any().any()
        or stations.station_id.duplicated().any()
        or stations.station_name.duplicated().any()
    ):
        raise RouteMetricError("空间目录站点编号或名称缺失、重复")
    positions = pd.read_csv(
        filesystem_path(directory / "station_road_positions.csv"), encoding="utf-8-sig"
    )
    from campus_traffic.preprocessing.build_spatial_catalogs import (
        validate_station_road_positions,
    )

    positions = validate_station_road_positions(positions, stations.station_id)
    coordinates = positions[["road_longitude", "road_latitude"]]
    positions["road_coordinate"] = list(coordinates.itertuples(index=False, name=None))
    stations = stations.merge(
        positions[["station_id", "road_coordinate"]],
        on="station_id",
        validate="one_to_one",
        sort=False,
    )
    nodes = {
        f["properties"]["node_id"]: tuple(f["geometry"]["coordinates"])
        for f in read("road-nodes.geojson")
    }
    edges = {}
    for feature in read("road-edges.geojson"):
        props = feature["properties"]
        edge_id = props["edge_id"]
        a, b = (props["node_a_id"], props["node_b_id"])
        geometry = tuple((tuple(c) for c in feature["geometry"]["coordinates"]))
        if edge_id in edges or a not in nodes or b not in nodes:
            raise RouteMetricError("道路边重复或引用未知节点")
        if (
            max(
                haversine_distance_m(geometry[0], nodes[a]),
                haversine_distance_m(geometry[-1], nodes[b]),
            )
            > ROAD_ENDPOINT_TOLERANCE_M
        ):
            raise RouteMetricError(f"道路边 {edge_id} 几何端点与节点偏差超过容差")
        lengths = cumulative_lengths(geometry)
        if lengths[-1] <= 0:
            raise RouteMetricError("道路边长度必须大于零")
        edges[edge_id] = RoadEdge(edge_id, a, b, geometry, lengths)
    return (stations, edges)


def window_demand_matrix(group):
    return (
        group.pivot(
            index="demand_event_time", columns="line_id", values="predicted_demand"
        )
        .reindex(index=[start for start, _ in PEAK_WINDOWS], columns=[1, 2, 3])
        .to_numpy(dtype=float)
    )


def check_output_directory(output, sources):
    output = Path(output).resolve()
    for source in sources:
        source = Path(source).resolve()
        if (
            output == source
            or output.is_relative_to(source)
            or source.is_relative_to(output)
        ):
            raise SchedulingError("调度输出不能覆盖或嵌套来源目录")


def load_result_table(path):
    """按写入浮点的往返精度读取结果，避免百万级汇总出现解析误差。"""
    return pd.read_csv(filesystem_path(path), encoding="utf-8-sig", float_precision="round_trip")
