from __future__ import annotations
from campus_traffic.file_io import filesystem_path
from .data_contracts import ACTIVITY_FLOW_COLUMNS, FLOW_KEY_COLUMNS, FLOW_REQUIRED_COLUMNS
from pathlib import Path
from typing import Any
import math
import json
from functools import partial
import pandas as pd
from campus_traffic.contracts import WEEKS, DAYS_OF_WEEK, DEMAND_EVENT_TIMES, make_issue as contract_issue
from campus_traffic.demand.prediction.demand_model_config import DemandModelConfig
DEFAULT_MODEL = DemandModelConfig()
TRIP_MULTIPLIERS = DEFAULT_MODEL.trip_multipliers

from campus_traffic.demand.diagnostics import InputReadError
from campus_traffic.demand.diagnostics import StatisticsInputError
from campus_traffic.demand.diagnostics import StatisticsValidationError
STAGE_NAME = 'course_driven_station_demand'
make_issue = partial(contract_issue, stage=STAGE_NAME)




def load_flow_input(path: Path) -> pd.DataFrame:
    """读取 UTF-8 课程 OD CSV，不更改源数据。"""

    if not filesystem_path(path).is_file():
        raise InputReadError(
            make_issue(
                "flow_input",
                "input_file_not_found",
                f"课程 OD 流向表不存在：{path}",
                source_id=str(path),
            )
        )
    try:
        return pd.read_csv(filesystem_path(path), dtype=str, encoding="utf-8-sig")
    except (OSError, UnicodeError, ValueError, pd.errors.ParserError) as exc:
        issue = make_issue(
            "flow_input",
            "input_read_error",
            f"无法读取课程 OD 流向表：{path}；原因：{exc}",
            source_id=str(path),
        )
        raise InputReadError(issue) from exc

def load_geojson(path: Path, source_name: str) -> dict[str, Any]:
    """读取一份 GeoJSON 文档，失败时返回结构化错误。"""

    if not filesystem_path(path).is_file():
        raise InputReadError(
            make_issue(
                source_name,
                "input_file_not_found",
                f"{source_name}不存在：{path}",
                source_id=str(path),
            )
        )
    try:
        with filesystem_path(path).open("r", encoding="utf-8-sig") as handle:
            document = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        issue = make_issue(
            source_name,
            "input_read_error",
            f"无法读取{source_name}：{path}；原因：{exc}",
            source_id=str(path),
        )
        raise InputReadError(issue) from exc
    if not isinstance(document, dict):
        raise InputReadError(
            make_issue(
                source_name,
                "invalid_geojson",
                f"{source_name}必须是 GeoJSON 对象",
                source_id=str(path),
            )
        )
    return document

def validate_flow_schema(flow_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验课程驱动模型所需字段。"""

    return [
        make_issue(
            "flow_input",
            "missing_required_column",
            f"课程 OD 流向表缺少必要字段：{column}",
            source_id=f"post_class_flows.{column}",
        )
        for column in FLOW_REQUIRED_COLUMNS
        if column not in flow_df.columns
    ]

def validate_and_normalize_flows(
    flow_df: pd.DataFrame,
) -> tuple[pd.DataFrame, list[dict[str, str]]]:
    """校验 OD 值并返回稳定的数值及文本类型。"""

    frame = flow_df.loc[:, list(FLOW_REQUIRED_COLUMNS)].copy()
    issues: list[dict[str, str]] = []

    if frame.empty:
        issues.append(
            make_issue(
                "flow_input",
                "empty_flow_input",
                "课程 OD 流向表不能为空",
                source_id="post_class_flows",
            )
        )

    for column in ("time", "origin_id", "destination_id", "flow_type"):
        missing = frame[column].isna() | frame[column].astype(str).str.strip().eq("")
        if bool(missing.any()):
            issues.append(
                make_issue(
                    "flow_input",
                    "missing_required_value",
                    f"字段 {column} 存在 {int(missing.sum())} 条空值",
                    source_id=f"post_class_flows.{column}",
                )
            )
        frame[column] = frame[column].fillna("").astype(str).str.strip()

    numeric_columns = ("week", "day_of_week", "student_count")
    numeric: dict[str, pd.Series] = {}
    for column in numeric_columns:
        values = pd.to_numeric(frame[column], errors="coerce")
        finite = values.map(
            lambda value: math.isfinite(float(value)) if pd.notna(value) else False
        )
        invalid = values.isna() | ~finite | values.mod(1).ne(0)
        if column == "student_count":
            invalid |= values.le(0)
        if bool(invalid.any()):
            issues.append(
                make_issue(
                    "flow_input",
                    "invalid_numeric_value",
                    f"字段 {column} 存在 {int(invalid.sum())} 条非法值",
                    source_id=f"post_class_flows.{column}",
                )
            )
        numeric[column] = values

    valid_week = numeric["week"].isin(WEEKS)
    if not bool(valid_week.all()):
        issues.append(
            make_issue(
                "flow_input",
                "invalid_week",
                f"week 必须位于 {WEEKS[0]}—{WEEKS[-1]}；存在 {int((~valid_week).sum())} 条非法记录",
                source_id="post_class_flows.week",
            )
        )
    valid_day = numeric["day_of_week"].isin(DAYS_OF_WEEK)
    if not bool(valid_day.all()):
        issues.append(
            make_issue(
                "flow_input",
                "invalid_day_of_week",
                f"day_of_week 必须位于 1—5；存在 {int((~valid_day).sum())} 条非法记录",
                source_id="post_class_flows.day_of_week",
            )
        )
    from campus_traffic.preprocessing.course_time_rules import (
        PERIOD_BY_RETURN_TIME, DORMITORY_DEPARTURE_TO_COURSE_START_TIME,
    )
    valid_time = frame["time"].isin(set(DEMAND_EVENT_TIMES) | set(PERIOD_BY_RETURN_TIME)
                                    | set(DORMITORY_DEPARTURE_TO_COURSE_START_TIME))
    if not bool(valid_time.all()):
        issues.append(
            make_issue(
                "flow_input",
                "invalid_demand_event_time",
                f"time 存在 {int((~valid_time).sum())} 条无法匹配倍率的记录",
                source_id="post_class_flows.time",
            )
        )
    valid_trip = frame["flow_type"].isin(TRIP_MULTIPLIERS)
    if not bool(valid_trip.all()):
        issues.append(
            make_issue(
                "flow_input",
                "invalid_flow_type",
                f"flow_type 存在 {int((~valid_trip).sum())} 条无法匹配倍率的记录",
                source_id="post_class_flows.flow_type",
            )
        )

    duplicate = frame.duplicated(list(FLOW_KEY_COLUMNS), keep=False)
    if bool(duplicate.any()):
        issues.append(
            make_issue(
                "flow_input",
                "duplicate_od_key",
                f"课程 OD 流向表存在 {int(duplicate.sum())} 条重复主键记录",
                source_id="|".join(FLOW_KEY_COLUMNS),
            )
        )

    if not issues:
        for column in numeric_columns:
            frame[column] = numeric[column].astype("int64")
    return frame, issues

def extract_location_coordinates(
    document: dict[str, Any],
) -> tuple[dict[str, tuple[float, float]], list[dict[str, str]]]:
    """校验标准地点 GeoJSON 并提取经纬度对。"""

    issues: list[dict[str, str]] = []
    coordinates: dict[str, tuple[float, float]] = {}
    seen_location_ids: set[str] = set()
    if document.get("type") != "FeatureCollection" or not isinstance(
        document.get("features"), list
    ):
        return {}, [
            make_issue(
                "location_catalog",
                "invalid_geojson",
                "地点目录必须是包含 features 数组的 GeoJSON FeatureCollection",
            )
        ]

    for position, feature in enumerate(document["features"], start=1):
        source_id = f"locations.features[{position}]"
        if not isinstance(feature, dict):
            issues.append(
                make_issue(
                    "location_catalog",
                    "invalid_feature",
                    f"第 {position} 个地点要素不是对象",
                    source_id=source_id,
                )
            )
            continue
        properties = feature.get("properties")
        geometry = feature.get("geometry")
        location_id = (
            str(properties.get("location_id", "")).strip()
            if isinstance(properties, dict)
            else ""
        )
        if not location_id:
            issues.append(
                make_issue(
                    "location_catalog",
                    "missing_location_id",
                    f"第 {position} 个地点缺少 location_id",
                    source_id=source_id,
                )
            )
            continue
        if location_id in seen_location_ids:
            issues.append(
                make_issue(
                    "location_catalog",
                    "duplicate_location_id",
                    f"地点目录存在重复 location_id：{location_id}",
                    source_id=location_id,
                )
            )
            continue
        seen_location_ids.add(location_id)
        if not isinstance(geometry, dict) or geometry.get("type") != "Point":
            issues.append(
                make_issue(
                    "location_catalog",
                    "invalid_location_geometry",
                    f"地点 {location_id} 必须使用 Point 几何",
                    source_id=location_id,
                )
            )
            continue
        raw_coordinates = geometry.get("coordinates")
        if not isinstance(raw_coordinates, (list, tuple)) or len(raw_coordinates) != 2:
            issues.append(
                make_issue(
                    "location_catalog",
                    "invalid_location_coordinates",
                    f"地点 {location_id} 必须包含 [经度, 纬度] 二元坐标",
                    source_id=location_id,
                )
            )
            continue
        try:
            longitude = float(raw_coordinates[0])
            latitude = float(raw_coordinates[1])
        except (TypeError, ValueError):
            longitude = latitude = math.nan
        if (
            not math.isfinite(longitude)
            or not math.isfinite(latitude)
            or not -180 <= longitude <= 180
            or not -90 <= latitude <= 90
        ):
            issues.append(
                make_issue(
                    "location_catalog",
                    "invalid_location_coordinates",
                    f"地点 {location_id} 的经纬度不是有限合法值",
                    source_id=location_id,
                )
            )
            continue
        coordinates[location_id] = (longitude, latitude)
    return coordinates, issues

def extract_station_mapping(
    document: dict[str, Any],
    location_coordinates: dict[str, tuple[float, float]],
) -> tuple[list[str], dict[str, str], list[dict[str, str]]]:
    """校验当前有效需求站点并建立地点到站点映射。"""

    issues: list[dict[str, str]] = []
    station_ids: list[str] = []
    location_to_station: dict[str, str] = {}
    if document.get("type") != "FeatureCollection" or not isinstance(
        document.get("features"), list
    ):
        return [], {}, [
            make_issue(
                "station_catalog",
                "invalid_geojson",
                "站点目录必须是包含 features 数组的 GeoJSON FeatureCollection",
            )
        ]

    features = document["features"]
    demand_feature_count = sum(
        1
        for feature in features
        if isinstance(feature, dict)
        and isinstance(feature.get("properties"), dict)
        and feature["properties"].get("demand_enabled", True) is not False
    )
    if demand_feature_count < 1:
        issues.append(
            make_issue(
                "station_catalog",
                "invalid_station_count",
                "站点目录至少需要一个需求站点",
                source_id="xiaobai-stops.features",
            )
        )

    seen_stations: set[str] = set()
    for position, properties, station_id, station_name in _station_records(features):
        source_id = f"xiaobai-stops.features[{position}]"
        if not station_id:
            issues.append(
                make_issue(
                    "station_catalog",
                    "missing_station_id",
                    f"第 {position} 个站点缺少 stop_id",
                    source_id=source_id,
                )
            )
            continue
        if station_id in seen_stations:
            issues.append(
                make_issue(
                    "station_catalog",
                    "duplicate_station_id",
                    f"站点目录存在重复 stop_id：{station_id}",
                    source_id=station_id,
                )
            )
            continue
        seen_stations.add(station_id)
        demand_enabled = properties.get("demand_enabled", True) is not False
        if demand_enabled:
            station_ids.append(station_id)

        served_locations = properties.get("served_locations")
        if not isinstance(served_locations, list):
            issues.append(
                make_issue(
                    "station_catalog",
                    "invalid_served_locations",
                    f"站点 {station_id} 的 served_locations 必须是数组",
                    source_id=station_id,
                )
            )
            continue
        if not demand_enabled:
            if served_locations:
                issues.append(
                    make_issue(
                        "station_catalog",
                        "disabled_station_has_service_locations",
                        f"非需求站点 {station_id} 不应配置 served_locations",
                        source_id=station_id,
                    )
                )
            continue
        for served_position, served in enumerate(served_locations, start=1):
            location_id = (
                str(served.get("location_id", "")).strip()
                if isinstance(served, dict)
                else ""
            )
            served_source = f"{station_id}.served_locations[{served_position}]"
            if not location_id:
                issues.append(
                    make_issue(
                        "station_catalog",
                        "missing_served_location_id",
                        f"站点 {station_id} 存在缺少 location_id 的服务地点",
                        source_id=served_source,
                    )
                )
                continue
            if location_id not in location_coordinates:
                issues.append(
                    make_issue(
                        "station_catalog",
                        "unknown_served_location",
                        f"站点 {station_id} 引用了不存在的地点 {location_id}",
                        source_id=served_source,
                    )
                )
                continue
            previous = location_to_station.get(location_id)
            if previous is not None:
                issues.append(
                    make_issue(
                        "station_catalog",
                        "duplicate_location_assignment",
                        f"地点 {location_id} 同时映射到站点 {previous} 和 {station_id}",
                        source_id=location_id,
                    )
                )
                continue
            location_to_station[location_id] = station_id
    return sorted(station_ids), location_to_station, issues

def validate_flow_references(
    flow_df: pd.DataFrame,
    location_coordinates: dict[str, tuple[float, float]],
    location_to_station: dict[str, str],
) -> list[dict[str, str]]:
    """确保每条 OD 均有坐标，且每个起点均有一处上车站。"""

    issues: list[dict[str, str]] = []
    referenced = set(flow_df["origin_id"]) | set(flow_df["destination_id"])
    missing_coordinates = sorted(referenced - set(location_coordinates))
    if missing_coordinates:
        issues.append(
            make_issue(
                "flow_reference",
                "missing_location_coordinates",
                "以下 OD 地点缺少坐标：" + "、".join(missing_coordinates),
                source_id="|".join(missing_coordinates),
            )
        )
    origins = set(flow_df["origin_id"])
    missing_stations = sorted(origins - set(location_to_station))
    if missing_stations:
        issues.append(
            make_issue(
                "flow_reference",
                "missing_origin_station",
                "以下 OD 起点缺少小白站点映射：" + "、".join(missing_stations),
                source_id="|".join(missing_stations),
            )
        )
    return issues

def load_station_names(path: Path, *, document=None) -> tuple[list[str], dict[str, str]]:
    """从显式提供的目录中校验站点名称。"""
    make_issue = partial(contract_issue, stage="station_demand_statistics")
    if document is None:
        if not filesystem_path(path).is_file():
            raise StatisticsInputError(
                make_issue(
                    "station_catalog",
                    "input_file_not_found",
                    f"小白站点目录不存在：{path}",
                    source_id=str(path),
                )
            )
        try:
            with filesystem_path(path).open("r", encoding="utf-8-sig") as handle:
                document = json.load(handle)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            issue = make_issue(
                "station_catalog",
                "input_read_error",
                f"无法读取小白站点目录：{path}；原因：{exc}",
                source_id=str(path),
            )
            raise StatisticsInputError(issue) from exc
    if not isinstance(document, dict) or document.get("type") != "FeatureCollection":
        raise StatisticsValidationError(
            [
                make_issue(
                    "station_catalog",
                    "invalid_geojson",
                    "小白站点目录必须是 GeoJSON FeatureCollection",
                    source_id=str(path),
                )
            ]
        )
    features = document.get("features")
    if not isinstance(features, list):
        raise StatisticsValidationError(
            [
                make_issue(
                    "station_catalog",
                    "invalid_geojson",
                    "小白站点目录必须包含 features 数组",
                    source_id=str(path),
                )
            ]
        )

    issues: list[dict[str, str]] = []
    names: dict[str, str] = {}
    all_station_ids: set[str] = set()
    used_names: dict[str, str] = {}
    for position, properties, station_id, station_name in _station_records(features):
        source_id = f"xiaobai-stops.features[{position}]"
        if not station_id or not station_name:
            issues.append(
                make_issue(
                    "station_catalog",
                    "missing_station_metadata",
                    f"第 {position} 个站点必须同时包含 stop_id 和 stop_name",
                    source_id=source_id,
                )
            )
            continue
        if station_id in all_station_ids:
            issues.append(
                make_issue(
                    "station_catalog",
                    "duplicate_station_id",
                    f"站点目录存在重复 stop_id：{station_id}",
                    source_id=station_id,
                )
            )
            continue
        all_station_ids.add(station_id)
        if station_name in used_names:
            issues.append(
                make_issue(
                    "station_catalog",
                    "duplicate_station_name",
                    f"站点名称 {station_name} 同时对应 {used_names[station_name]} 和 {station_id}",
                    source_id=station_name,
                )
            )
            continue
        if properties.get("demand_enabled", True) is not False:
            names[station_id] = station_name
        used_names[station_name] = station_id
    if not names:
        issues.append(
            make_issue(
                "station_catalog",
                "invalid_station_count",
                "站点目录至少需要一个需求站点",
                source_id="xiaobai-stops.features",
            )
        )
    if issues:
        raise StatisticsValidationError(issues)
    return sorted(names), names


def read_model_catalogs(location_path, station_path):
    locations = load_geojson(location_path, 'location_catalog')
    stations = load_geojson(station_path, 'station_catalog')
    coordinates, issues = extract_location_coordinates(locations)
    station_ids, mapping, station_issues = extract_station_mapping(stations, coordinates)
    issues += station_issues
    if issues:
        raise BlockingValidationError(issues)
    checked_ids, names = load_station_names(station_path, document=stations)
    if checked_ids != station_ids:
        raise ValueError('需求站点目录不一致')
    return locations, stations, coordinates, station_ids, mapping, names

from campus_traffic.demand.diagnostics import BlockingValidationError


def _station_records(features):
    for position, feature in enumerate(features, start=1):
        properties = feature.get('properties') if isinstance(feature, dict) else None
        station_id = str(properties.get('stop_id', '')).strip() if isinstance(properties, dict) else ''
        station_name = str(properties.get('stop_name', '')).strip() if isinstance(properties, dict) else ''
        yield position, properties, station_id, station_name

__all__ = ["ACTIVITY_FLOW_COLUMNS", "FLOW_KEY_COLUMNS", "FLOW_REQUIRED_COLUMNS", "load_flow_input", "load_geojson", "validate_flow_schema", "validate_and_normalize_flows", "extract_location_coordinates", "extract_station_mapping", "validate_flow_references", "load_station_names", "read_model_catalogs"]
