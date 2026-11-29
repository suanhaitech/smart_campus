from __future__ import annotations
from dataclasses import dataclass
import pandas as pd
from campus_traffic.preprocessing.diagnostics import make_issue, VALIDATION_COLUMNS
STAGE_NAME = 'course_location_filtering'
REQUIRED_COLUMNS = ('session_id', 'course', 'classes', 'room')
FAMILY_KEY_COLUMNS = ('course', 'classes')
FAILED_LOCATION = '分配失败'
NO_LOCATION_REQUIRED = '不需要'
FAILED_EXCLUSION_TYPE = 'failed_location_family'
NO_NEED_EXCLUSION_TYPE = 'no_location_required_row'
FAILED_EXCLUSION_REASON = '同一课程与班级组合中至少一条排课地点为“分配失败”，因此整组排除'
NO_NEED_EXCLUSION_REASON = '该排课记录不需要实体教学地点，因此仅删除当前记录'
AUDIT_COLUMNS = ('family_course', 'family_classes', 'exclusion_type', 'exclusion_reason', 'trigger_session_ids')

@dataclass(frozen=True)
class FilterResult:
    """过滤后的课表分区及其互斥掩码。"""
    cleaned: pd.DataFrame
    failed_family_rows: pd.DataFrame
    no_need_rows: pd.DataFrame
    failed_family_mask: pd.Series
    no_need_mask: pd.Series

def validate_schema(schedule_df: pd.DataFrame) -> list[dict[str, str]]:
    """报告过滤和校验所需但缺失的列。"""
    return [make_issue(stage='course_location_filtering', record_type='schedule', source_id=column, error_type='missing_required_column', error_message=f'缺少必要字段：{column}', action='stop') for column in REQUIRED_COLUMNS if column not in schedule_df.columns]

def validate_required_values(schedule_df: pd.DataFrame) -> list[dict[str, str]]:
    """报告真实空值和重复的源课程记录标识符。"""
    issues: list[dict[str, str]] = []
    for column in REQUIRED_COLUMNS:
        missing_count = int(schedule_df[column].isna().sum())
        if missing_count:
            issues.append(make_issue(stage='course_location_filtering', record_type='schedule', source_id=column, error_type='missing_required_value', error_message=f'字段“{column}”存在 {missing_count} 条真正的空值', action='stop'))
    duplicate_mask = schedule_df['session_id'].duplicated(keep=False)
    if bool(duplicate_mask.any()):
        duplicate_rows = int(duplicate_mask.sum())
        duplicate_values = int(schedule_df.loc[duplicate_mask, 'session_id'].value_counts(dropna=False).shape[0])
        issues.append(make_issue(stage='course_location_filtering', record_type='schedule', source_id='session_id', error_type='duplicate_session_id', error_message=f'session_id 不唯一：涉及 {duplicate_values} 个 ID、{duplicate_rows} 条记录', action='stop'))
    return issues

def build_family_keys(schedule_df: pd.DataFrame) -> pd.DataFrame:
    """为无效地点生成唯一且精确的课程与班级组合键。"""
    return schedule_df.loc[schedule_df['room'].eq(FAILED_LOCATION), list(FAMILY_KEY_COLUMNS)].drop_duplicates()

def identify_failed_families(schedule_df: pd.DataFrame) -> pd.MultiIndex:
    """返回无效课程族的精确匹配索引。"""
    return pd.MultiIndex.from_frame(build_family_keys(schedule_df))

def filter_invalid_locations(schedule_df: pd.DataFrame, failed_family_index: pd.MultiIndex) -> FilterResult:
    """先应用无效课程族级联排除，再移除其余无需求记录。"""
    row_family_index = pd.MultiIndex.from_frame(schedule_df.loc[:, list(FAMILY_KEY_COLUMNS)])
    failed_family_mask = pd.Series(row_family_index.isin(failed_family_index), index=schedule_df.index, dtype=bool)
    no_need_mask = ~failed_family_mask & schedule_df['room'].eq(NO_LOCATION_REQUIRED)
    keep_mask = ~(failed_family_mask | no_need_mask)
    return FilterResult(cleaned=schedule_df.loc[keep_mask].copy(), failed_family_rows=schedule_df.loc[failed_family_mask].copy(), no_need_rows=schedule_df.loc[no_need_mask].copy(), failed_family_mask=failed_family_mask, no_need_mask=no_need_mask)

def _build_trigger_map(schedule_df: pd.DataFrame) -> dict[tuple[object, object], str]:
    """将每个无效课程族映射到稳定排序的触发课程记录 ID。"""
    trigger_rows = schedule_df.loc[schedule_df['room'].eq(FAILED_LOCATION), [*FAMILY_KEY_COLUMNS, 'session_id']]
    trigger_map: dict[tuple[object, object], str] = {}
    for family_key, family_rows in trigger_rows.groupby(list(FAMILY_KEY_COLUMNS), dropna=False, sort=False):
        key = tuple(family_key)
        trigger_ids = sorted((str(value) for value in family_rows['session_id'].tolist()))
        trigger_map[key] = ','.join(trigger_ids)
    return trigger_map

def build_exclusion_report(schedule_df: pd.DataFrame, result: FilterResult) -> pd.DataFrame:
    """按源顺序为每项互斥排除生成审计记录。"""
    excluded_mask = result.failed_family_mask | result.no_need_mask
    audit_df = schedule_df.loc[excluded_mask].copy()
    failed_flags = result.failed_family_mask.loc[excluded_mask].tolist()
    trigger_map = _build_trigger_map(schedule_df)
    audit_df['family_course'] = audit_df['course']
    audit_df['family_classes'] = audit_df['classes']
    audit_df['exclusion_type'] = [FAILED_EXCLUSION_TYPE if is_failed else NO_NEED_EXCLUSION_TYPE for is_failed in failed_flags]
    audit_df['exclusion_reason'] = [FAILED_EXCLUSION_REASON if is_failed else NO_NEED_EXCLUSION_REASON for is_failed in failed_flags]
    audit_df['trigger_session_ids'] = [trigger_map[course, classes] if is_failed else str(session_id) for course, classes, session_id, is_failed in zip(audit_df['course'], audit_df['classes'], audit_df['session_id'], failed_flags, strict=True)]
    return audit_df.loc[:, [*schedule_df.columns, *AUDIT_COLUMNS]]

def validate_filter_result(schedule_df: pd.DataFrame, failed_family_index: pd.MultiIndex, result: FilterResult, exclusion_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验级联语义、守恒、结构和记录标识。"""
    issues: list[dict[str, str]] = []
    if list(result.cleaned.columns) != list(schedule_df.columns):
        issues.append(make_issue(stage='course_location_filtering', record_type='schedule', source_id='', error_type='output_schema_mismatch', error_message='清洗结果字段名称或字段顺序与输入不一致', action='stop'))
    unexpected_rooms = result.cleaned['room'].isin([FAILED_LOCATION, NO_LOCATION_REQUIRED])
    if bool(unexpected_rooms.any()):
        issues.append(make_issue(stage='course_location_filtering', record_type='schedule', source_id='', error_type='invalid_location_remains', error_message=f'清洗结果仍包含 {int(unexpected_rooms.sum())} 条异常地点记录', action='stop'))
    cleaned_family_index = pd.MultiIndex.from_frame(result.cleaned.loc[:, list(FAMILY_KEY_COLUMNS)])
    remaining_failed_family_count = int(cleaned_family_index.isin(failed_family_index).sum())
    if remaining_failed_family_count:
        issues.append(make_issue(stage='course_location_filtering', record_type='schedule', source_id='', error_type='failed_family_remains', error_message=f'清洗结果仍包含 {remaining_failed_family_count} 条属于分配失败课程族的记录', action='stop'))
    overlap_count = int((result.failed_family_mask & result.no_need_mask).sum())
    if overlap_count:
        issues.append(make_issue(stage='course_location_filtering', record_type='schedule', source_id='', error_type='exclusion_partition_overlap', error_message=f'两类删除集合存在 {overlap_count} 条重叠记录', action='stop'))
    expected_total = len(result.cleaned) + len(result.failed_family_rows) + len(result.no_need_rows)
    if len(schedule_df) != expected_total:
        issues.append(make_issue(stage='course_location_filtering', record_type='schedule', source_id='', error_type='row_count_mismatch', error_message=f'行数不守恒：输入 {len(schedule_df)}，保留与两类删除合计 {expected_total}', action='stop'))
    excluded_mask = result.failed_family_mask | result.no_need_mask
    expected_cleaned = schedule_df.loc[~excluded_mask]
    if not expected_cleaned.equals(result.cleaned):
        issues.append(make_issue(stage='course_location_filtering', record_type='schedule', source_id='', error_type='retained_record_mismatch', error_message='保留记录的字段、顺序、session_id 或字段值发生变化', action='stop'))
    expected_audit_source = schedule_df.loc[excluded_mask]
    actual_audit_source = exclusion_df.loc[:, list(schedule_df.columns)]
    if not expected_audit_source.equals(actual_audit_source):
        issues.append(make_issue(stage='course_location_filtering', record_type='schedule', source_id='', error_type='exclusion_source_mismatch', error_message='删除审计中的原始字段、记录顺序或字段值与输入不一致', action='stop'))
    expected_exclusion_count = len(result.failed_family_rows) + len(result.no_need_rows)
    if len(exclusion_df) != expected_exclusion_count:
        issues.append(make_issue(stage='course_location_filtering', record_type='schedule', source_id='', error_type='exclusion_count_mismatch', error_message=f'删除审计行数 {len(exclusion_df)} 与删除记录总数 {expected_exclusion_count} 不一致', action='stop'))
    cleaned_ids = set(result.cleaned['session_id'].tolist())
    excluded_ids = set(exclusion_df['session_id'].tolist())
    if cleaned_ids.intersection(excluded_ids):
        issues.append(make_issue(stage='course_location_filtering', record_type='schedule', source_id='', error_type='session_id_partition_overlap', error_message='清洗结果与删除审计存在重叠 session_id', action='stop'))
    if not cleaned_ids.issubset(set(schedule_df['session_id'].tolist())):
        issues.append(make_issue(stage='course_location_filtering', record_type='schedule', source_id='', error_type='unknown_output_session_id', error_message='清洗结果出现输入中不存在的 session_id', action='stop'))
    return issues

def build_validation_exclusions(exclusion_df: pd.DataFrame) -> pd.DataFrame:
    """将排除审计记录转换为共用校验报告记录。"""
    error_types = exclusion_df['exclusion_type'].replace({NO_NEED_EXCLUSION_TYPE: 'no_location_required'})
    return pd.DataFrame({'stage': STAGE_NAME, 'record_type': 'schedule', 'source_id': exclusion_df['session_id'].astype(str), 'error_type': error_types, 'error_message': exclusion_df['exclusion_reason'], 'action': 'exclude'}, columns=VALIDATION_COLUMNS)
