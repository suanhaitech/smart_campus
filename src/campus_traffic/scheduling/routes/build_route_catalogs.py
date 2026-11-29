"""沿声明的道路序列计算线路；表格与空间输出共用路段计算结果。"""

from __future__ import annotations
import math
from dataclasses import dataclass
import pandas as pd
from .parse_route_table import ParsedRoutes

EARTH_MEAN_RADIUS_M = 6371008.8
ROAD_ENDPOINT_TOLERANCE_M = 2.0
GEOJSON_LENGTH_TOLERANCE_M = 0.001


class RouteMetricError(RuntimeError):
    """线路长度输入未通过阻断性校验时抛出。"""


@dataclass(frozen=True)
class RoadEdge:
    edge_id: str
    node_a: str
    node_b: str
    geometry: tuple[tuple[float, float], ...]
    cumulative_length_m: tuple[float, ...]

    @property
    def length_m(self) -> float:
        return self.cumulative_length_m[-1]


@dataclass(frozen=True)
class Projection:
    distance_m: float
    measure_m: float
    coordinate: tuple[float, float]


def haversine_distance_m(
    first: tuple[float, float], second: tuple[float, float]
) -> float:
    first_latitude = math.radians(first[1])
    second_latitude = math.radians(second[1])
    latitude_delta = second_latitude - first_latitude
    longitude_delta = math.radians(second[0] - first[0])
    haversine = (
        math.sin(latitude_delta / 2.0) ** 2
        + math.cos(first_latitude)
        * math.cos(second_latitude)
        * math.sin(longitude_delta / 2.0) ** 2
    )
    return 2.0 * EARTH_MEAN_RADIUS_M * math.asin(math.sqrt(haversine))


def cumulative_lengths(geometry: tuple[tuple[float, float], ...]) -> tuple[float, ...]:
    values = [0.0]
    for first, second in zip(geometry, geometry[1:]):
        values.append(values[-1] + haversine_distance_m(first, second))
    return tuple(values)


def project_onto_edge(point: tuple[float, float], edge: RoadEdge) -> Projection:
    latitude_radians = math.radians(point[1])
    x_scale = EARTH_MEAN_RADIUS_M * math.cos(latitude_radians) * math.pi / 180.0
    y_scale = EARTH_MEAN_RADIUS_M * math.pi / 180.0
    best: Projection | None = None
    for index, (first, second) in enumerate(zip(edge.geometry, edge.geometry[1:])):
        first_x = (first[0] - point[0]) * x_scale
        first_y = (first[1] - point[1]) * y_scale
        second_x = (second[0] - point[0]) * x_scale
        second_y = (second[1] - point[1]) * y_scale
        delta_x = second_x - first_x
        delta_y = second_y - first_y
        denominator = delta_x * delta_x + delta_y * delta_y
        fraction = (
            max(0.0, min(1.0, -(first_x * delta_x + first_y * delta_y) / denominator))
            if denominator
            else 0.0
        )
        distance_m = math.hypot(
            first_x + fraction * delta_x, first_y + fraction * delta_y
        )
        measure_m = edge.cumulative_length_m[index] + fraction * (
            edge.cumulative_length_m[index + 1] - edge.cumulative_length_m[index]
        )
        candidate = Projection(
            distance_m=distance_m,
            measure_m=measure_m,
            coordinate=(
                point[0] + (first_x + fraction * delta_x) / x_scale,
                point[1] + (first_y + fraction * delta_y) / y_scale,
            ),
        )
        if best is None or candidate.distance_m < best.distance_m:
            best = candidate
    assert best is not None
    return best


def shared_node(first: RoadEdge, second: RoadEdge) -> str:
    shared = {first.node_a, first.node_b} & {second.node_a, second.node_b}
    if len(shared) != 1:
        raise RouteMetricError(
            f"相邻道路边 {first.edge_id}、{second.edge_id} 必须共享且只共享一个节点"
        )
    return shared.pop()


def slice_edge_geometry(
    edge: RoadEdge, start_measure_m: float, end_measure_m: float
) -> tuple[tuple[float, float], ...]:
    """返回从起始里程到结束里程方向的道路边子段。"""
    reverse = start_measure_m > end_measure_m
    low, high = sorted((start_measure_m, end_measure_m))

    def coordinate_at(measure_m: float) -> tuple[float, float]:
        for index, (start, end) in enumerate(
            zip(edge.cumulative_length_m, edge.cumulative_length_m[1:])
        ):
            if measure_m <= end or index == len(edge.geometry) - 2:
                fraction = 0.0 if end == start else (measure_m - start) / (end - start)
                first, second = (edge.geometry[index], edge.geometry[index + 1])
                return (
                    first[0] + fraction * (second[0] - first[0]),
                    first[1] + fraction * (second[1] - first[1]),
                )
        raise AssertionError("道路边里程超出范围")

    coordinates = [coordinate_at(low)]
    coordinates.extend(
        (
            coordinate
            for coordinate, measure in zip(
                edge.geometry[1:-1], edge.cumulative_length_m[1:-1]
            )
            if low < measure < high
        )
    )
    coordinates.append(coordinate_at(high))
    if reverse:
        coordinates.reverse()
    return tuple(coordinates)


def _calculate_segment(
    from_name: str,
    to_name: str,
    edge_ids: tuple[str, ...],
    station_coordinates: dict[str, tuple[float, float]],
    edges: dict[str, RoadEdge],
    snap_tolerance_m: float,
) -> tuple[float, float, float, tuple[tuple[float, float], ...]]:
    missing = [edge_id for edge_id in edge_ids if edge_id not in edges]
    if missing:
        raise RouteMetricError(f"{from_name}→{to_name} 引用了未知道路边：{missing}")
    route_edges = [edges[edge_id] for edge_id in edge_ids]
    from_projection = project_onto_edge(station_coordinates[from_name], route_edges[0])
    to_projection = project_onto_edge(station_coordinates[to_name], route_edges[-1])
    if max(from_projection.distance_m, to_projection.distance_m) > snap_tolerance_m:
        raise RouteMetricError(
            f"{from_name}→{to_name} 的停车点距指定道路边超过 {snap_tolerance_m:g} 米：起点 {from_projection.distance_m:.3f} 米，终点 {to_projection.distance_m:.3f} 米"
        )
    if len(route_edges) == 1:
        length_m = abs(to_projection.measure_m - from_projection.measure_m)
        geometry_parts = [
            slice_edge_geometry(
                route_edges[0], from_projection.measure_m, to_projection.measure_m
            )
        ]
    else:
        shared_nodes = [
            shared_node(first, second)
            for first, second in zip(route_edges, route_edges[1:])
        ]
        for edge, incoming, outgoing in zip(
            route_edges[1:-1], shared_nodes, shared_nodes[1:]
        ):
            if incoming == outgoing:
                raise RouteMetricError(
                    f"{from_name}→{to_name} 在道路边 {edge.edge_id} 无法唯一确定方向"
                )
        first_edge = route_edges[0]
        first_shared = shared_nodes[0]
        first_end_measure = (
            first_edge.length_m if first_shared == first_edge.node_b else 0.0
        )
        length_m = (
            first_edge.length_m - from_projection.measure_m
            if first_shared == first_edge.node_b
            else from_projection.measure_m
        )
        geometry_parts = [
            slice_edge_geometry(
                first_edge, from_projection.measure_m, first_end_measure
            )
        ]
        length_m += sum((edge.length_m for edge in route_edges[1:-1]))
        for edge, incoming, outgoing in zip(
            route_edges[1:-1], shared_nodes, shared_nodes[1:]
        ):
            start_measure = 0.0 if incoming == edge.node_a else edge.length_m
            end_measure = 0.0 if outgoing == edge.node_a else edge.length_m
            geometry_parts.append(slice_edge_geometry(edge, start_measure, end_measure))
        last_edge = route_edges[-1]
        last_shared = shared_nodes[-1]
        last_start_measure = (
            0.0 if last_shared == last_edge.node_a else last_edge.length_m
        )
        length_m += (
            to_projection.measure_m
            if last_shared == last_edge.node_a
            else last_edge.length_m - to_projection.measure_m
        )
        geometry_parts.append(
            slice_edge_geometry(last_edge, last_start_measure, to_projection.measure_m)
        )
    geometry: list[tuple[float, float]] = []
    for part in geometry_parts:
        geometry.extend(part if not geometry else part[1:])
    if len(geometry) < 2:
        raise RouteMetricError(f"{from_name}→{to_name} 无法生成有效线路几何")
    return (
        length_m,
        from_projection.distance_m,
        to_projection.distance_m,
        tuple(geometry),
    )


def calculate_segment_length(
    from_name: str,
    to_name: str,
    edge_ids: tuple[str, ...],
    station_coordinates: dict[str, tuple[float, float]],
    edges: dict[str, RoadEdge],
    snap_tolerance_m: float,
) -> tuple[float, float, float]:
    length_m, from_snap, to_snap, _ = _calculate_segment(
        from_name, to_name, edge_ids, station_coordinates, edges, snap_tolerance_m
    )
    return (length_m, from_snap, to_snap)


def calculate_route_metrics(
    parsed: ParsedRoutes,
    stations: pd.DataFrame,
    edges: dict[str, RoadEdge],
    snap_tolerance_m: float,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, object], float]:
    station_coordinates = dict(
        zip(stations["station_name"], stations["road_coordinate"])
    )
    station_ids = dict(zip(stations["station_name"], stations["station_id"]))
    route_names = set(parsed.station_occurrences["station_name"])
    unknown_stations = sorted(route_names - set(station_coordinates))
    if unknown_stations:
        raise RouteMetricError(f"路线表存在未知站点：{unknown_stations}")
    if snap_tolerance_m <= 0 or not math.isfinite(snap_tolerance_m):
        raise RouteMetricError("停车点吸附容差必须是正有限数值")
    records: list[dict[str, object]] = []
    snap_distances: list[float] = []
    features = []
    for row in parsed.segments.itertuples(index=False):
        length_m, from_snap, to_snap, geometry = _calculate_segment(
            row.from_station_name,
            row.to_station_name,
            row.edge_ids,
            station_coordinates,
            edges,
            snap_tolerance_m,
        )
        snap_distances.extend((from_snap, to_snap))
        records.append(
            {
                "line_id": int(row.line_id),
                "segment_index": int(row.segment_index),
                "from_station_id": station_ids[row.from_station_name],
                "from_station_name": row.from_station_name,
                "to_station_id": station_ids[row.to_station_name],
                "to_station_name": row.to_station_name,
                "edge_sequence": ",".join(row.edge_ids),
                "segment_length_m": length_m,
            }
        )
        if (
            abs(cumulative_lengths(geometry)[-1] - length_m)
            > GEOJSON_LENGTH_TOLERANCE_M
        ):
            raise RouteMetricError("线路几何长度与运营区段长度不一致")
        properties = {**records[-1], "edge_sequence": list(row.edge_ids)}
        features.append(
            {
                "type": "Feature",
                "properties": properties,
                "geometry": {
                    "type": "LineString",
                    "coordinates": [list(c) for c in geometry],
                },
            }
        )
    segments = pd.DataFrame.from_records(records)
    summary_records: list[dict[str, object]] = []
    for line_id, group in segments.groupby("line_id", sort=True):
        occurrences = parsed.station_occurrences.loc[
            parsed.station_occurrences["line_id"].eq(line_id), "station_name"
        ]
        total_length_m = float(group["segment_length_m"].sum())
        summary_records.append(
            {
                "line_id": int(line_id),
                "station_occurrence_count": len(occurrences),
                "unique_station_count": occurrences.nunique(),
                "segment_count": len(group),
                "route_length_m": total_length_m,
                "route_length_km": total_length_m / 1000.0,
            }
        )
    summary = pd.DataFrame.from_records(summary_records)
    return (
        segments,
        summary,
        {"type": "FeatureCollection", "features": features},
        max(snap_distances, default=0.0),
    )
