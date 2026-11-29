from __future__ import annotations
NO_SERVED_LOCATION = '暂无'
ENDPOINT_TOLERANCE_DEGREES = 1e-05
import math
from typing import Any
import pandas as pd
import ast
import sys
from collections import defaultdict
LOCATION_COLUMNS = ['地点编号', '地点名称', '经度', '纬度']
ROAD_NODE_COLUMNS = ['节点编号', '经度', '纬度', '节点类型']
ROAD_EDGE_COLUMNS = ['道路边编号', '节点A', '节点B', '道路几何']
XIAOBAI_STOP_COLUMNS = ['小白站点编号', '小白站点名称', '经度', '纬度', '服务建筑站点id']

class DataValidationError(ValueError):
    """源数据无法安全转换时抛出。"""

def warn(message: str) -> None:
    print(f'警告: {message}', file=sys.stderr)

def require_complete_rows(frame: pd.DataFrame, columns: list[str], source_name: str) -> None:
    missing_rows = frame.index[frame[columns].isna().any(axis=1)].tolist()
    if missing_rows:
        excel_rows = '、'.join((str(index + 2) for index in missing_rows))
        raise DataValidationError(f'{source_name} 的 Sheet1 第 {excel_rows} 行缺少必填数据')

def clean_text_columns(frame: pd.DataFrame, columns: list[str]) -> None:
    for column in columns:
        frame[column] = frame[column].map(lambda value: str(value).strip())
        empty_rows = frame.index[frame[column] == ''].tolist()
        if empty_rows:
            excel_rows = '、'.join((str(index + 2) for index in empty_rows))
            raise DataValidationError(f'字段“{column}”在 Sheet1 第 {excel_rows} 行为空')

def convert_coordinates(frame: pd.DataFrame, longitude_column: str, latitude_column: str, source_name: str) -> None:
    for column in (longitude_column, latitude_column):
        try:
            frame[column] = pd.to_numeric(frame[column], errors='raise').astype(float)
        except (TypeError, ValueError) as error:
            raise DataValidationError(f'{source_name} 的字段“{column}”包含无法转换为浮点数的值') from error
        invalid_rows = frame.index[~frame[column].map(lambda value: math.isfinite(float(value)))].tolist()
        if invalid_rows:
            excel_rows = '、'.join((str(index + 2) for index in invalid_rows))
            raise DataValidationError(f'{source_name} 的字段“{column}”在 Sheet1 第 {excel_rows} 行不是有限数值')

def validate_unique_ids(frame: pd.DataFrame, column: str, source_name: str) -> None:
    duplicate_values = sorted(set(frame.loc[frame[column].duplicated(keep=False), column].tolist()))
    if duplicate_values:
        joined = '、'.join(duplicate_values)
        raise DataValidationError(f'{source_name} 存在重复的{column}: {joined}')

def location_category(location_id: str) -> str:
    if location_id.startswith('T'):
        return 'teaching'
    if location_id.startswith('D'):
        return 'dormitory'
    if location_id.startswith('C'):
        return 'dining'
    return 'other'

def build_locations(frame: pd.DataFrame, *, source_name: str='空间输入') -> tuple[dict[str, Any], dict[str, dict[str, str]], int]:
    frame = frame.copy()
    require_complete_rows(frame, LOCATION_COLUMNS, source_name)
    clean_text_columns(frame, ['地点编号', '地点名称'])
    convert_coordinates(frame, '经度', '纬度', source_name)
    validate_unique_ids(frame, '地点编号', source_name)
    features: list[dict[str, Any]] = []
    locations_by_id: dict[str, dict[str, str]] = {}
    for _, row in frame.iterrows():
        location_id = row['地点编号']
        properties = {'location_id': location_id, 'location_name': row['地点名称'], 'location_category': location_category(location_id)}
        locations_by_id[location_id] = properties
        features.append({'type': 'Feature', 'properties': properties, 'geometry': {'type': 'Point', 'coordinates': [row['经度'], row['纬度']]}})
    collection = {'type': 'FeatureCollection', 'features': features}
    return (collection, locations_by_id, len(features))

def build_road_nodes(frame: pd.DataFrame, *, source_name: str='空间输入') -> tuple[dict[str, Any], dict[str, tuple[float, float]], int]:
    frame = frame.copy()
    require_complete_rows(frame, ROAD_NODE_COLUMNS, source_name)
    clean_text_columns(frame, ['节点编号', '节点类型'])
    convert_coordinates(frame, '经度', '纬度', source_name)
    validate_unique_ids(frame, '节点编号', source_name)
    coordinates_by_id: dict[str, tuple[float, float]] = {}
    node_ids_by_coordinate: dict[tuple[float, float], list[str]] = defaultdict(list)
    features: list[dict[str, Any]] = []
    for _, row in frame.iterrows():
        node_id = row['节点编号']
        coordinates = (row['经度'], row['纬度'])
        coordinates_by_id[node_id] = coordinates
        node_ids_by_coordinate[coordinates].append(node_id)
        features.append({'type': 'Feature', 'properties': {'node_id': node_id, 'node_type': row['节点类型']}, 'geometry': {'type': 'Point', 'coordinates': [coordinates[0], coordinates[1]]}})
    for coordinates, node_ids in node_ids_by_coordinate.items():
        if len(node_ids) > 1:
            warn(f"节点 {'、'.join(node_ids)} 使用相同坐标 [{coordinates[0]}, {coordinates[1]}]；保留全部节点，不自动合并")
    collection = {'type': 'FeatureCollection', 'features': features}
    return (collection, coordinates_by_id, len(features))

def parse_road_geometry(edge_id: str, raw_geometry: object) -> list[list[float]]:
    try:
        parsed = ast.literal_eval(str(raw_geometry).strip())
    except (SyntaxError, ValueError) as error:
        raise DataValidationError(f'道路边 {edge_id} 的道路几何无法解析: {error}') from error
    if not isinstance(parsed, (list, tuple)):
        raise DataValidationError(f'道路边 {edge_id} 的道路几何必须是坐标序列')
    coordinates: list[list[float]] = []
    for position, coordinate in enumerate(parsed, start=1):
        if not isinstance(coordinate, (list, tuple)) or len(coordinate) != 2:
            raise DataValidationError(f'道路边 {edge_id} 的第 {position} 个坐标不是二元坐标')
        try:
            longitude = float(coordinate[0])
            latitude = float(coordinate[1])
        except (TypeError, ValueError) as error:
            raise DataValidationError(f'道路边 {edge_id} 的第 {position} 个坐标不是有效数值') from error
        if not math.isfinite(longitude) or not math.isfinite(latitude):
            raise DataValidationError(f'道路边 {edge_id} 的第 {position} 个坐标不是有限数值')
        coordinates.append([longitude, latitude])
    if len(coordinates) < 2:
        raise DataValidationError(f'道路边 {edge_id} 的道路几何少于两个坐标')
    return coordinates

def coordinate_delta(first: list[float] | tuple[float, float], second: list[float] | tuple[float, float]) -> float:
    return math.hypot(first[0] - second[0], first[1] - second[1])

def build_road_edges(node_coordinates: dict[str, tuple[float, float]], frame: pd.DataFrame, *, source_name: str='空间输入') -> tuple[dict[str, Any], int, list[str]]:
    frame = frame.copy()
    require_complete_rows(frame, ROAD_EDGE_COLUMNS, source_name)
    clean_text_columns(frame, ['道路边编号', '节点A', '节点B'])
    validate_unique_ids(frame, '道路边编号', source_name)
    features: list[dict[str, Any]] = []
    skipped_edges: list[str] = []
    fatal_errors: list[str] = []
    for _, row in frame.iterrows():
        edge_id = row['道路边编号']
        node_a_id = row['节点A']
        node_b_id = row['节点B']
        missing_nodes = [node_id for node_id in (node_a_id, node_b_id) if node_id not in node_coordinates]
        if missing_nodes:
            fatal_errors.append(f"道路边 {edge_id} 引用了不存在的节点: {'、'.join(missing_nodes)}")
            continue
        try:
            coordinates = parse_road_geometry(edge_id, row['道路几何'])
        except DataValidationError as error:
            fatal_errors.append(str(error))
            continue
        distinct_coordinates = {tuple(coordinate) for coordinate in coordinates}
        if len(distinct_coordinates) < 2:
            warn(f'道路边 {edge_id} 为零长度道路，已跳过，不写入 GeoJSON')
            skipped_edges.append(edge_id)
            continue
        start_delta = coordinate_delta(coordinates[0], node_coordinates[node_a_id])
        if start_delta > ENDPOINT_TOLERANCE_DEGREES:
            warn(f'道路边 {edge_id} 首坐标不接近节点A {node_a_id} （坐标差 {start_delta:.8f}°）；保留原始几何')
        end_delta = coordinate_delta(coordinates[-1], node_coordinates[node_b_id])
        if end_delta > ENDPOINT_TOLERANCE_DEGREES:
            warn(f'道路边 {edge_id} 末坐标不接近节点B {node_b_id} （坐标差 {end_delta:.8f}°）；保留原始几何')
        features.append({'type': 'Feature', 'properties': {'edge_id': edge_id, 'node_a_id': node_a_id, 'node_b_id': node_b_id}, 'geometry': {'type': 'LineString', 'coordinates': coordinates}})
    if fatal_errors:
        details = '\n'.join((f'- {message}' for message in fatal_errors))
        raise DataValidationError(f'道路边数据存在严重错误:\n{details}')
    collection = {'type': 'FeatureCollection', 'features': features}
    return (collection, len(features), skipped_edges)

def parse_served_location_ids(stop_id: str, raw_value: object) -> list[str]:
    normalized = str(raw_value).strip()
    if normalized == NO_SERVED_LOCATION:
        return []
    raw_ids = normalized.split(',')
    served_location_ids = [location_id.strip() for location_id in raw_ids]
    if any((not location_id for location_id in served_location_ids)):
        raise DataValidationError(f'小白站点 {stop_id} 的服务建筑站点id包含空编号')
    duplicate_ids = sorted({location_id for location_id in served_location_ids if served_location_ids.count(location_id) > 1})
    if duplicate_ids:
        raise DataValidationError(f"小白站点 {stop_id} 的服务地点编号重复: {'、'.join(duplicate_ids)}")
    return served_location_ids

def build_xiaobai_stops(locations_by_id: dict[str, dict[str, str]], frame: pd.DataFrame, *, source_name: str='空间输入') -> tuple[dict[str, Any], int, int]:
    stop_frame = frame.copy()
    require_complete_rows(stop_frame, XIAOBAI_STOP_COLUMNS, source_name)
    clean_text_columns(stop_frame, ['小白站点编号', '小白站点名称', '服务建筑站点id'])
    convert_coordinates(stop_frame, '经度', '纬度', source_name)
    validate_unique_ids(stop_frame, '小白站点编号', source_name)
    invalid_coordinate_messages: list[str] = []
    stop_ids_by_coordinate: dict[tuple[float, float], list[str]] = defaultdict(list)
    stop_ids_by_served_location: dict[str, list[str]] = defaultdict(list)
    stop_features: list[dict[str, Any]] = []
    service_assignment_count = 0
    for row_index, row in stop_frame.iterrows():
        stop_id = row['小白站点编号']
        stop_name = row['小白站点名称']
        longitude = float(row['经度'])
        latitude = float(row['纬度'])
        if not -180 <= longitude <= 180:
            invalid_coordinate_messages.append(f'站点 {stop_id}（Sheet1 第 {row_index + 2} 行）经度超出 [-180, 180]')
        if not -90 <= latitude <= 90:
            invalid_coordinate_messages.append(f'站点 {stop_id}（Sheet1 第 {row_index + 2} 行）纬度超出 [-90, 90]')
        served_location_ids = parse_served_location_ids(stop_id, row['服务建筑站点id'])
        missing_location_ids = [location_id for location_id in served_location_ids if location_id not in locations_by_id]
        if missing_location_ids:
            raise DataValidationError(f"小白站点 {stop_id} 引用了不存在的服务地点: {'、'.join(missing_location_ids)}")
        served_locations = [dict(locations_by_id[location_id]) for location_id in served_location_ids]
        for location_id in served_location_ids:
            stop_ids_by_served_location[location_id].append(stop_id)
        service_assignment_count += len(served_location_ids)
        stop_ids_by_coordinate[longitude, latitude].append(stop_id)
        properties: dict[str, Any] = {'stop_id': stop_id, 'stop_name': stop_name, 'served_locations': served_locations}
        if not served_location_ids:
            properties['demand_enabled'] = False
        stop_features.append({'type': 'Feature', 'properties': properties, 'geometry': {'type': 'Point', 'coordinates': [longitude, latitude]}})
    if invalid_coordinate_messages:
        details = '\n'.join((f'- {message}' for message in invalid_coordinate_messages))
        raise DataValidationError(f'小白站点坐标范围错误:\n{details}')
    for coordinates, stop_ids in stop_ids_by_coordinate.items():
        if len(stop_ids) > 1:
            warn(f"小白站点 {'、'.join(stop_ids)} 使用相同坐标 [{coordinates[0]}, {coordinates[1]}]；保留全部站点")
    for location_id, stop_ids in stop_ids_by_served_location.items():
        if len(stop_ids) > 1:
            warn(f"地点 {location_id} 同时由小白站点 {'、'.join(stop_ids)} 服务；保留全部关联")
    unserved_location_ids = [location_id for location_id in locations_by_id if location_id not in stop_ids_by_served_location]
    if unserved_location_ids:
        warn(f"地点 {'、'.join(unserved_location_ids)} 没有关联小白站点；仍保留在地点 GeoJSON 中")
    stop_collection = {'type': 'FeatureCollection', 'features': stop_features}
    return (stop_collection, service_assignment_count, len(unserved_location_ids))


def build_station_road_positions(frame, stops):
    """读取道路映射坐标并与已经校验的站点目录一一核对。"""
    columns = ['小白站点编号', '映射道路经纬度']
    require_complete_rows(frame, columns, '站点道路映射')
    data = frame.loc[:, columns].copy()
    clean_text_columns(data, ['小白站点编号'])
    validate_unique_ids(data, '小白站点编号', '站点道路映射')
    expected = [f['properties']['stop_id'] for f in stops['features']]
    if data['小白站点编号'].tolist() != expected:
        raise DataValidationError('道路映射站点与空间目录的编号或顺序不一致')
    coordinates = []
    for stop_id, value in data.itertuples(index=False, name=None):
        try:
            longitude, latitude = ast.literal_eval(str(value).strip().replace('（', '(').replace('）', ')'))
            coordinates.append((float(longitude), float(latitude)))
        except (SyntaxError, ValueError, TypeError) as error:
            raise DataValidationError(f'站点 {stop_id} 道路映射坐标无法解析') from error
    result = pd.DataFrame(coordinates, columns=['road_longitude', 'road_latitude'])
    result.insert(0, 'station_id', expected)
    return validate_station_road_positions(result, expected)


def validate_station_road_positions(frame, station_ids):
    """生成与落盘读取共享同一站点身份、顺序和坐标判断。"""
    columns=['station_id','road_longitude','road_latitude']
    if list(frame.columns)!=columns:
        raise DataValidationError('道路映射产物字段不匹配')
    result=frame.copy()
    require_complete_rows(result,columns,'站点道路映射')
    clean_text_columns(result,['station_id'])
    validate_unique_ids(result,'station_id','站点道路映射')
    if result.station_id.tolist()!=list(station_ids):
        raise DataValidationError('道路映射站点与空间目录的编号或顺序不一致')
    convert_coordinates(result,'road_longitude','road_latitude','站点道路映射')
    if not result.road_longitude.between(-180,180).all() or not result.road_latitude.between(-90,90).all():
        raise DataValidationError('站点道路映射坐标超出经纬度范围')
    return result
