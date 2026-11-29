from __future__ import annotations
from typing import Any, Sequence
from dataclasses import dataclass
import pandas as pd
from campus_traffic.preprocessing.diagnostics import make_issue
OUTPUT_COLUMNS = ('raw_location', 'location_id', 'location_name', 'location_type')
UNMAPPED_COLUMNS = ('source', 'raw_location', 'extracted_location_key', 'reason')
INVALID_LOCATION_RESIDUES = frozenset({'分配失败', '不需要'})

def validate_input_schema(schedule_df: pd.DataFrame, dorm_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验必需的输入列。"""
    issues: list[dict[str, str]] = []
    if 'room' not in schedule_df.columns:
        issues.append(make_issue(stage='location_mapping', record_type='location', source_id='room', error_type='missing_required_column', error_message='清洗后排课表缺少必要字段：room', action='manual_review_required'))
    if 'dormitory_name' not in dorm_df.columns:
        issues.append(make_issue(stage='location_mapping', record_type='location', source_id='dormitory_name', error_type='missing_required_column', error_message='班级宿舍人数分布表缺少必要字段：dormitory_name', action='manual_review_required'))
    return issues

def validate_input_values(schedule_df: pd.DataFrame, dorm_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验真实空值和无效课表地点残留。"""
    issues: list[dict[str, str]] = []
    room_null_count = int(schedule_df['room'].isna().sum())
    if room_null_count:
        issues.append(make_issue(stage='location_mapping', record_type='location', source_id='room', error_type='missing_required_value', error_message=f'room 存在 {room_null_count} 条真正的空值', action='manual_review_required'))
    dorm_null_count = int(dorm_df['dormitory_name'].isna().sum())
    if dorm_null_count:
        issues.append(make_issue(stage='location_mapping', record_type='location', source_id='dormitory_name', error_type='missing_required_value', error_message=f'dormitory_name 存在 {dorm_null_count} 条真正的空值', action='manual_review_required'))
    residue_counts = schedule_df['room'].value_counts(dropna=True)
    for residue in INVALID_LOCATION_RESIDUES:
        count = int(residue_counts.get(residue, 0))
        if count:
            issues.append(make_issue(stage='location_mapping', record_type='location', source_id=residue, error_type='invalid_location_residue', error_message=f'清洗后排课表仍包含地点“{residue}”，共 {count} 条记录', action='manual_review_required'))
    return issues

def extract_teaching_locations(schedule_df: pd.DataFrame) -> list[str]:
    """按首次出现顺序提取每个不同的原始教室。"""
    return schedule_df['room'].drop_duplicates().tolist()

def extract_dormitory_locations(dorm_df: pd.DataFrame) -> list[str]:
    """按首次出现顺序提取每个不同的原始宿舍。"""
    return dorm_df['dormitory_name'].drop_duplicates().tolist()

def map_teaching_locations(raw_locations: Sequence[str], catalog: LocationCatalog | None) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, str]]]:
    """将首个连字符前的精确教学楼前缀映射到标准元数据。"""
    teaching_buildings = catalog.teaching_buildings
    mapped_rows: list[dict[str, str]] = []
    unmapped_rows: list[dict[str, str]] = []
    issues: list[dict[str, str]] = []
    for raw_location in raw_locations:
        if '-' not in raw_location:
            reason = '教学地点缺少英文半角连字符“-”'
            unmapped_rows.append({'source': 'course_schedule', 'raw_location': raw_location, 'extracted_location_key': '', 'reason': reason})
            issues.append(make_issue(stage='location_mapping', record_type='location', source_id=raw_location, error_type='invalid_location_format', error_message=reason, action='manual_review_required'))
            continue
        building_key = raw_location.split('-', 1)[0]
        building = teaching_buildings.get(building_key)
        if building is None:
            reason = '教学楼前缀不在标准教学楼字典中'
            unmapped_rows.append({'source': 'course_schedule', 'raw_location': raw_location, 'extracted_location_key': building_key, 'reason': reason})
            issues.append(make_issue(stage='location_mapping', record_type='location', source_id=raw_location, error_type='unmapped_teaching_location', error_message=f'无法精确映射教学地点“{raw_location}”，提取键为“{building_key}”', action='manual_review_required'))
            continue
        mapped_rows.append({'raw_location': raw_location, 'location_id': building['location_id'], 'location_name': building['location_name'], 'location_type': 'teaching_building'})
    return (pd.DataFrame(mapped_rows, columns=OUTPUT_COLUMNS), pd.DataFrame(unmapped_rows, columns=UNMAPPED_COLUMNS), issues)

def map_dormitory_locations(raw_locations: Sequence[str], catalog: LocationCatalog | None) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, str]]]:
    """将精确宿舍名称映射到标准元数据。"""
    dormitories = catalog.dormitories
    mapped_rows: list[dict[str, str]] = []
    unmapped_rows: list[dict[str, str]] = []
    issues: list[dict[str, str]] = []
    for raw_location in raw_locations:
        dormitory = dormitories.get(raw_location)
        if dormitory is None:
            reason = '宿舍名称不在标准宿舍字典中'
            unmapped_rows.append({'source': 'class_dorm_distribution', 'raw_location': raw_location, 'extracted_location_key': raw_location, 'reason': reason})
            issues.append(make_issue(stage='location_mapping', record_type='location', source_id=raw_location, error_type='unmapped_dormitory', error_message=f'无法精确映射宿舍地点“{raw_location}”', action='manual_review_required'))
            continue
        mapped_rows.append({'raw_location': raw_location, 'location_id': dormitory['location_id'], 'location_name': dormitory['location_name'], 'location_type': 'dormitory'})
    return (pd.DataFrame(mapped_rows, columns=OUTPUT_COLUMNS), pd.DataFrame(unmapped_rows, columns=UNMAPPED_COLUMNS), issues)

def combine_location_mappings(teaching_mapping: pd.DataFrame, dormitory_mapping: pd.DataFrame) -> tuple[pd.DataFrame, list[dict[str, str]]]:
    """合并两类源映射，并按规定的类型和标识符排序。"""
    issues: list[dict[str, str]] = []
    teaching_raw = set(teaching_mapping['raw_location'].tolist())
    dormitory_raw = set(dormitory_mapping['raw_location'].tolist())
    for raw_location in sorted(teaching_raw.intersection(dormitory_raw)):
        issues.append(make_issue(stage='location_mapping', record_type='location', source_id=raw_location, error_type='raw_location_conflict', error_message=f'原始地点“{raw_location}”同时出现在教学地点与宿舍地点中', action='manual_review_required'))
    combined = pd.concat([teaching_mapping, dormitory_mapping], ignore_index=True).loc[:, list(OUTPUT_COLUMNS)]
    type_order = combined['location_type'].map({'teaching_building': 0, 'dormitory': 1})
    combined = combined.assign(_type_order=type_order).sort_values(['_type_order', 'location_id', 'raw_location'], kind='mergesort', ignore_index=True).drop(columns='_type_order')
    return (combined, issues)

def _standard_metadata_by_id(catalog: LocationCatalog | None) -> dict[str, tuple[str, str]]:
    """返回以标准 ID 索引的权威地点元数据。"""
    return catalog.metadata_by_id

def validate_location_mapping(mapping_df: pd.DataFrame, teaching_locations: Sequence[str], dormitory_locations: Sequence[str], catalog: LocationCatalog | None) -> list[dict[str, str]]:
    """校验输出的唯一性、覆盖范围、数量、ID 和标准元数据。"""
    issues: list[dict[str, str]] = []
    if list(mapping_df.columns) != list(OUTPUT_COLUMNS):
        issues.append(make_issue(stage='location_mapping', record_type='location', source_id='', error_type='location_metadata_mismatch', error_message='地点映射输出字段名称或顺序不正确', action='manual_review_required'))
    duplicate_mask = mapping_df['raw_location'].duplicated(keep=False)
    for raw_location in mapping_df.loc[duplicate_mask, 'raw_location'].drop_duplicates():
        issues.append(make_issue(stage='location_mapping', record_type='location', source_id=str(raw_location), error_type='raw_location_conflict', error_message=f'raw_location“{raw_location}”在最终映射中不唯一', action='manual_review_required'))
    expected_count = len(teaching_locations) + len(dormitory_locations)
    if len(mapping_df) != expected_count:
        issues.append(make_issue(stage='location_mapping', record_type='location', source_id='', error_type='mapping_count_mismatch', error_message=f'映射数量不守恒：预期 {expected_count}，实际 {len(mapping_df)}', action='manual_review_required'))
    standard_metadata = _standard_metadata_by_id(catalog)
    for row in mapping_df.itertuples(index=False):
        expected_metadata = standard_metadata.get(row.location_id)
        if expected_metadata is None:
            issues.append(make_issue(stage='location_mapping', record_type='location', source_id=str(row.raw_location), error_type='invalid_location_id', error_message=f'地点编号“{row.location_id}”不在指定标准字典中', action='manual_review_required'))
            continue
        expected_name, expected_type = expected_metadata
        if (row.location_name, row.location_type) != (expected_name, expected_type):
            issues.append(make_issue(stage='location_mapping', record_type='location', source_id=str(row.raw_location), error_type='location_metadata_mismatch', error_message=f'地点“{row.raw_location}”的编号、名称或类型与标准字典不一致', action='manual_review_required'))
        if row.location_id.startswith('T') and row.location_type != 'teaching_building':
            issues.append(make_issue(stage='location_mapping', record_type='location', source_id=str(row.raw_location), error_type='location_metadata_mismatch', error_message=f'T 类编号“{row.location_id}”必须属于 teaching_building', action='manual_review_required'))
        if row.location_id.startswith('D') and row.location_type != 'dormitory':
            issues.append(make_issue(stage='location_mapping', record_type='location', source_id=str(row.raw_location), error_type='location_metadata_mismatch', error_message=f'D 类编号“{row.location_id}”必须属于 dormitory', action='manual_review_required'))
    metadata_counts = mapping_df.groupby('location_id', dropna=False)[['location_name', 'location_type']].apply(lambda group: len(group.drop_duplicates()))
    for location_id, count in metadata_counts.items():
        if int(count) > 1:
            issues.append(make_issue(stage='location_mapping', record_type='location', source_id=str(location_id), error_type='location_metadata_mismatch', error_message=f'地点编号“{location_id}”对应多个标准名称或地点类型', action='manual_review_required'))
    expected_raw = set(teaching_locations).union(dormitory_locations)
    actual_raw = set(mapping_df['raw_location'].tolist())
    for missing in sorted(expected_raw - actual_raw):
        issues.append(make_issue(stage='location_mapping', record_type='location', source_id=str(missing), error_type='mapping_count_mismatch', error_message=f'输入地点“{missing}”未出现在最终映射中', action='manual_review_required'))
    for extra in sorted(actual_raw - expected_raw):
        issues.append(make_issue(stage='location_mapping', record_type='location', source_id=str(extra), error_type='mapping_count_mismatch', error_message=f'最终映射包含输入中不存在的地点“{extra}”', action='manual_review_required'))
    return issues

class LocationCatalogError(ValueError):
    """标准地点目录缺失或格式错误时抛出。"""

@dataclass(frozen=True)
class LocationCatalog:
    """按名称索引的已校验教学楼和宿舍元数据。"""
    teaching_buildings: dict[str, dict[str, str]]
    dormitories: dict[str, dict[str, str]]

    @property
    def metadata_by_id(self) -> dict[str, tuple[str, str]]:
        metadata: dict[str, tuple[str, str]] = {}
        for item in self.teaching_buildings.values():
            metadata[item['location_id']] = (item['location_name'], 'teaching_building')
        for item in self.dormitories.values():
            metadata[item['location_id']] = (item['location_name'], 'dormitory')
        return metadata

def _require_nonempty_string(properties: dict[str, Any], field: str) -> str:
    value = properties.get(field)
    if not isinstance(value, str) or not value.strip():
        raise LocationCatalogError(f'地点目录字段 {field} 必须是非空字符串')
    return value.strip()

def parse_location_catalog(payload: dict[str, Any]) -> LocationCatalog:
    if not isinstance(payload, dict) or payload.get('type') != 'FeatureCollection':
        raise LocationCatalogError('地点目录必须是 GeoJSON FeatureCollection')
    features = payload.get('features')
    if not isinstance(features, list):
        raise LocationCatalogError('地点目录 features 必须是数组')
    teaching: dict[str, dict[str, str]] = {}
    dormitories: dict[str, dict[str, str]] = {}
    seen_ids: set[str] = set()
    seen_names: set[str] = set()
    for index, feature in enumerate(features):
        if not isinstance(feature, dict) or feature.get('type') != 'Feature':
            raise LocationCatalogError(f'地点目录第 {index + 1} 项不是合法 Feature')
        properties = feature.get('properties')
        if not isinstance(properties, dict):
            raise LocationCatalogError(f'地点目录第 {index + 1} 项缺少 properties')
        location_id = _require_nonempty_string(properties, 'location_id')
        location_name = _require_nonempty_string(properties, 'location_name')
        category = _require_nonempty_string(properties, 'location_category')
        if category not in {'teaching', 'dormitory', 'dining'}:
            raise LocationCatalogError(f'地点 {location_id} 的 location_category 必须为 teaching、dormitory 或 dining')
        if location_id in seen_ids:
            raise LocationCatalogError(f'地点目录存在重复 location_id：{location_id}')
        if location_name in seen_names:
            raise LocationCatalogError(f'地点目录存在重复 location_name：{location_name}')
        expected_prefix = {'teaching': 'T', 'dormitory': 'D', 'dining': 'C'}[category]
        if not location_id.startswith(expected_prefix):
            raise LocationCatalogError(f'地点 {location_id} 的编号前缀与分类 {category} 不一致')
        metadata = {'location_id': location_id, 'location_name': location_name}
        if category != 'dining':
            target = teaching if category == 'teaching' else dormitories
            target[location_name] = metadata
        seen_ids.add(location_id)
        seen_names.add(location_name)
    if not teaching:
        raise LocationCatalogError('地点目录至少需要一个教学地点')
    if not dormitories:
        raise LocationCatalogError('地点目录至少需要一个宿舍地点')
    return LocationCatalog(teaching_buildings=teaching, dormitories=dormitories)
