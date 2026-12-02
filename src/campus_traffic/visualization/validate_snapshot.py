"""快照文件、展示契约与跨文件引用校验。"""
from campus_traffic.file_io import filesystem_path, sha256_file

from pathlib import Path
import math
from .read_visualization_inputs import read_json, station_names, VIEW_FILES


def validate_snapshot(directory):
    from .build_demand_views import validate_deterministic_dataset
    from .build_schedule_views import validate_dataset, validate_route_geojson

    directory = Path(directory).resolve()
    manifest = read_json(directory / "snapshot.json")
    if manifest.get("schema_version") != 1 or manifest.get("allocation_method") not in (
        "od_direct_equal",
        "station_equal",
    ):
        raise ValueError("快照清单版本或分配方式非法")
    records = manifest["artifacts"]
    if len(records) != len(VIEW_FILES) or {r["path"] for r in records} != set(
        VIEW_FILES
    ):
        raise ValueError("快照文件集合不完整或重复")
    for record in records:
        path = (directory / record["path"]).resolve()
        if (
            not path.is_relative_to(directory)
            or not filesystem_path(path).is_file()
            or sha256_file(path) != record["sha256"]
            or filesystem_path(path).stat().st_size != record["size"]
        ):
            raise ValueError("快照文件缺失、越界或哈希不符")
    for name in VIEW_FILES[:4]:
        document = read_json(directory / name)
        if document.get("type") != "FeatureCollection" or not isinstance(
            document.get("features"), list
        ):
            raise ValueError("空间产物不是 GeoJSON FeatureCollection")
    stops = read_json(directory / "xiaobai-stops.geojson")
    names = station_names(stops)
    all_stops = {f["properties"]["stop_id"] for f in stops["features"]}
    demand = read_json(directory / "station-demand.json")
    schedule = read_json(directory / "v6-scheduling.json")
    validate_deterministic_dataset(demand, names)
    validate_dataset(schedule)
    expected_versions = {
        "demand": demand["schema_version"],
        "schedule": schedule["schema_version"],
    }
    if manifest["display_versions"] != expected_versions:
        raise ValueError("快照展示版本不符")
    if (demand["schema_version"], schedule["schema_version"]) != (
        (3, 3) if manifest["allocation_method"] == "od_direct_equal" else (2, 3)
    ):
        raise ValueError("分配方式与展示格式不符")
    if set(demand["events"]) != set(schedule["events"]):
        raise ValueError("需求与调度日期窗口集合不符")
    routes = validate_route_geojson(read_json(directory / "xiaobai-routes.geojson"))
    lengths = {i: 0.0 for i in (1, 2, 3)}
    for feature in routes["features"]:
        props = feature["properties"]
        if (
            props["from_station_id"] not in all_stops
            or props["to_station_id"] not in all_stops
        ):
            raise ValueError("线路引用未知站点")
        lengths[props["line_id"]] += props["segment_length_m"]
    for key, event in schedule["events"].items():
        for line in event["lines"]:
            if not math.isclose(
                line["route_length_m"],
                lengths[line["line_id"]],
                abs_tol=1e-3,
                rel_tol=0,
            ):
                raise ValueError("线路几何与方案长度不符")
        records = demand["events"][key]
        total = sum(
            r["direct_predicted"]
            if manifest["allocation_method"] == "od_direct_equal"
            else r["predicted_boarding_count"]
            for r in records
        )
        if not math.isclose(total, event["total_demand"], abs_tol=1e-8, rel_tol=0):
            raise ValueError("站点需求与调度需求不符")
        if manifest["allocation_method"] == "od_direct_equal":
            cov = event["coverage"]
            for metric, column in [
                ("direct_demand", "direct_predicted"),
                ("uncovered_demand", "uncovered_predicted"),
                ("same_stop_excluded", "same_stop_excluded_predicted"),
            ]:
                if cov[metric] != sum(r[column] for r in records):
                    raise ValueError("需求与调度覆盖分类不符")
    return {
        "events": len(schedule["events"]),
        "stations": len(names),
        "scenario_id": manifest["scenario_id"],
        "allocation_method": manifest["allocation_method"],
    }
