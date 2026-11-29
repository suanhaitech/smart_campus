from __future__ import annotations
STAGE_NAME = 'class_schedule_timeline'
from campus_traffic.preprocessing.course_time_rules import START_TIME_MAP, END_TIME_MAP
from dataclasses import dataclass
import pandas as pd
from pandas.api.types import is_integer_dtype
from campus_traffic.preprocessing.diagnostics import make_issue, VALIDATION_COLUMNS
from campus_traffic.preprocessing.course_time_rules import DIRECT_NEXT_START_BY_END, DIRECT_TRANSITIONS, PERIOD_BY_START_SLOT
SCHEDULE_REQUIRED_COLUMNS = ('session_id', 'course', 'course_type', 'order', 'classes', 'student_count', 'teachers', 'teacher_ids', 'teacher_names', 'room', 'start_week', 'end_week', 'day', 'start_slot', 'end_slot')
SCHEDULE_NON_NULL_COLUMNS = ('session_id', 'course', 'course_type', 'order', 'classes', 'student_count', 'room', 'start_week', 'end_week', 'day', 'start_slot', 'end_slot')
LOCATION_REQUIRED_COLUMNS = ('raw_location', 'location_id', 'location_name', 'location_type')
DORM_REQUIRED_COLUMNS = ('class_name', 'student_count')
OUTPUT_COLUMNS = ('week', 'day_of_week', 'session_id', 'course', 'course_type', 'order', 'source_classes', 'class_name', 'scheduled_student_count', 'student_count', 'teachers', 'teacher_ids', 'teacher_names', 'start_week', 'end_week', 'start_slot', 'end_slot', 'start_time', 'end_time', 'raw_location', 'building_id', 'building_name', 'next_session_id', 'next_building_id', 'next_building_name', 'movement_type')
EXCLUSION_COLUMNS = ('exclusion_type', 'exclusion_reason', 'class_name', 'week', 'day_of_week', 'session_id', 'course', 'start_slot', 'end_slot', 'raw_location', 'related_session_ids')
VALID_SLOT_PAIRS = frozenset({(1, 2), (3, 4), (5, 6), (7, 8), (9, 10)})
MOVEMENT_TYPES = frozenset({'next_building', 'same_building', 'return_dormitory'})
EXCLUSION_REASONS = {'unmatched_class': '班级无法与宿舍人数分布表中的 class_name 精确关联', 'class_schedule_conflict': '同一班级、教学周和星期存在重复开始节次，保守排除冲突所在教学阶段', 'unmapped_location': '课程 room 无法精确关联到唯一的教学楼地点映射', 'invalid_week_range': '教学周范围无效，必须为整数且 start_week 小于或等于 end_week', 'invalid_day': '星期字段无效，day 必须为 1 至 7 的整数', 'invalid_slot': '课程节次无效，必须属于 1-2、3-4、5-6、7-8、9-10', 'invalid_class_token': '按中文顿号拆分后出现空班级名称'}

@dataclass(frozen=True)
class ConflictResult:
    """课程冲突掩码、计数及相关触发课程记录。"""
    conflict_mask: pd.Series
    group_count: int
    day_count: int
    related_session_ids: dict[tuple[object, object, object, object], str]

def validate_input_schema(schedule_df: pd.DataFrame, location_df: pd.DataFrame, dorm_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验处理及输出所需的全部列。"""
    issues: list[dict[str, str]] = []
    for source_name, frame, required in (('清洗后排课表', schedule_df, SCHEDULE_REQUIRED_COLUMNS), ('地点映射表', location_df, LOCATION_REQUIRED_COLUMNS), ('班级宿舍人数分布表', dorm_df, DORM_REQUIRED_COLUMNS)):
        for column in required:
            if column not in frame.columns:
                issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id=column, error_type='missing_required_column', error_message=f'{source_name}缺少必要字段：{column}', action='stop'))
    return issues

def validate_input_integrity(schedule_df: pd.DataFrame, location_df: pd.DataFrame, dorm_df: pd.DataFrame) -> list[dict[str, str]]:
    """校验会使下游输出不可靠的结构性约束。"""
    issues: list[dict[str, str]] = []
    for column in SCHEDULE_NON_NULL_COLUMNS:
        count = int(schedule_df[column].isna().sum())
        if count:
            issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id=column, error_type='missing_required_value', error_message=f'排课字段“{column}”存在 {count} 条真正的空值', action='stop'))
    duplicate_sessions = schedule_df['session_id'].duplicated(keep=False)
    if bool(duplicate_sessions.any()):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='session_id', error_type='duplicate_session_id', error_message=f'排课表存在 {int(duplicate_sessions.sum())} 条重复 session_id 记录', action='stop'))
    for column in DORM_REQUIRED_COLUMNS:
        count = int(dorm_df[column].isna().sum())
        if count:
            issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id=column, error_type='missing_required_value', error_message=f'宿舍分布字段“{column}”存在 {count} 条真正的空值', action='stop'))
    dorm_counts = pd.to_numeric(dorm_df['student_count'], errors='coerce')
    invalid_dorm_counts = dorm_counts.isna() | dorm_counts.le(0) | dorm_counts.mod(1).ne(0)
    if bool(invalid_dorm_counts.any()):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='student_count', error_type='invalid_student_count', error_message=f'班级宿舍人数分布表存在 {int(invalid_dorm_counts.sum())} 条非正整数 student_count', action='stop'))
    for column in LOCATION_REQUIRED_COLUMNS:
        count = int(location_df[column].isna().sum())
        if count:
            issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id=column, error_type='missing_required_value', error_message=f'地点映射字段“{column}”存在 {count} 条真正的空值', action='stop'))
    duplicate_locations = location_df['raw_location'].duplicated(keep=False)
    if bool(duplicate_locations.any()):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='raw_location', error_type='duplicate_location_mapping', error_message=f'地点映射表存在 {int(duplicate_locations.sum())} 条重复 raw_location 记录', action='stop'))
    metadata_counts = location_df.groupby('location_id', dropna=False)[['location_name', 'location_type']].apply(lambda group: len(group.drop_duplicates()))
    if bool(metadata_counts.gt(1).any()):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='location_id', error_type='location_metadata_mismatch', error_message='地点映射表中同一 location_id 对应多个名称或类型', action='stop'))
    return issues

def build_class_student_counts(dorm_df: pd.DataFrame) -> pd.Series:
    """按精确班级名称汇总所有宿舍和性别人数。"""
    numeric_counts = pd.to_numeric(dorm_df['student_count'], errors='raise').astype('int64')
    prepared = dorm_df.assign(_student_count=numeric_counts)
    return prepared.groupby('class_name', sort=False, dropna=False)['_student_count'].sum()

def map_course_locations(schedule_df: pd.DataFrame, location_df: pd.DataFrame) -> pd.DataFrame:
    """将每个教室精确关联到教学楼映射记录。"""
    teaching_locations = location_df.loc[location_df['location_type'].eq('teaching_building'), ['raw_location', 'location_id', 'location_name']].rename(columns={'location_id': 'building_id', 'location_name': 'building_name'})
    prepared = schedule_df.copy()
    prepared['_source_row_order'] = range(len(prepared))
    mapped = prepared.merge(teaching_locations, left_on='room', right_on='raw_location', how='left', sort=False, validate='many_to_one')
    mapped['raw_location'] = mapped['room']
    return mapped

def split_classes(schedule_df: pd.DataFrame) -> pd.DataFrame:
    """仅按中文顿号拆分，并保留条目顺序。"""
    prepared = schedule_df.rename(columns={'classes': 'source_classes', 'student_count': 'scheduled_student_count'}).copy()
    prepared['class_name'] = prepared['source_classes'].map(lambda value: value.split('、'))
    split_df = prepared.explode('class_name', ignore_index=True).copy()
    split_df['_class_token_order'] = split_df.groupby('_source_row_order', sort=False).cumcount()
    return split_df

def expand_weeks(split_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """将有效起止周范围展开为包含端点的整数区间。"""
    start_week = pd.to_numeric(split_df['start_week'], errors='coerce')
    end_week = pd.to_numeric(split_df['end_week'], errors='coerce')
    valid_range = start_week.notna() & end_week.notna() & start_week.mod(1).eq(0) & end_week.mod(1).eq(0) & start_week.le(end_week)
    invalid_week_rows = split_df.loc[~valid_range].copy()
    valid = split_df.loc[valid_range].copy()
    valid['start_week'] = start_week.loc[valid_range].astype('int64')
    valid['end_week'] = end_week.loc[valid_range].astype('int64')
    valid['week'] = [list(range(start, end + 1)) for start, end in zip(valid['start_week'], valid['end_week'], strict=True)]
    expanded = valid.explode('week', ignore_index=True).copy()
    expanded['week'] = expanded['week'].astype('int64')
    return (expanded, invalid_week_rows)

def map_course_times(expanded_df: pd.DataFrame) -> pd.DataFrame:
    """解析已校验的数字课位并附加正式时间。"""
    result = expanded_df.copy()
    result['day_of_week'] = pd.to_numeric(result['day'], errors='coerce')
    result['start_slot'] = pd.to_numeric(result['start_slot'], errors='coerce')
    result['end_slot'] = pd.to_numeric(result['end_slot'], errors='coerce')
    result['_valid_day'] = result['day_of_week'].notna() & result['day_of_week'].mod(1).eq(0) & result['day_of_week'].between(1, 7)
    valid_pairs = pd.Series([(start, end) in VALID_SLOT_PAIRS if pd.notna(start) and pd.notna(end) else False for start, end in zip(result['start_slot'], result['end_slot'], strict=True)], index=result.index, dtype=bool)
    result['_valid_slot'] = valid_pairs
    result['start_time'] = result['start_slot'].map(START_TIME_MAP)
    result['end_time'] = result['end_slot'].map(END_TIME_MAP)
    return result

def identify_unmatched_classes(expanded_df: pd.DataFrame, class_student_counts: pd.Series) -> pd.Series:
    """找出宿舍人数统计中缺失的精确班级名称。"""
    return expanded_df['class_name'].map(class_student_counts).isna()

def identify_schedule_conflicts(expanded_df: pd.DataFrame) -> ConflictResult:
    """查找班级重复开课时段，并标记受影响的教学时段。"""
    eligible = expanded_df['class_name'].notna() & expanded_df['class_name'].ne('') & expanded_df['_valid_day'] & expanded_df['_valid_slot']
    start_key_columns = ['class_name', 'week', 'day_of_week', 'start_slot']
    day_key_columns = ['class_name', 'week', 'day_of_week']
    period_key_columns = [*day_key_columns, '_course_period']
    group_sizes = expanded_df.loc[eligible].groupby(start_key_columns, sort=False, dropna=False).size()
    conflict_groups = group_sizes.loc[group_sizes.gt(1)]
    if conflict_groups.empty:
        return ConflictResult(conflict_mask=pd.Series(False, index=expanded_df.index, dtype=bool), group_count=0, day_count=0, related_session_ids={})
    conflict_start_keys = conflict_groups.index
    row_start_index = pd.MultiIndex.from_frame(expanded_df.loc[:, start_key_columns])
    conflict_member_mask = pd.Series(row_start_index.isin(conflict_start_keys), index=expanded_df.index, dtype=bool)
    conflict_periods = conflict_groups.reset_index().loc[:, start_key_columns]
    conflict_periods['_course_period'] = conflict_periods['start_slot'].map(PERIOD_BY_START_SLOT)
    conflict_periods = conflict_periods.loc[:, period_key_columns].drop_duplicates()
    conflict_period_index = pd.MultiIndex.from_frame(conflict_periods)
    row_period_keys = expanded_df.loc[:, day_key_columns].copy()
    row_period_keys['_course_period'] = expanded_df['start_slot'].map(PERIOD_BY_START_SLOT)
    row_period_index = pd.MultiIndex.from_frame(row_period_keys)
    conflict_mask = pd.Series(row_period_index.isin(conflict_period_index), index=expanded_df.index, dtype=bool)
    related: dict[tuple[object, object, object, object], str] = {}
    conflict_members = expanded_df.loc[conflict_member_mask].copy()
    conflict_members['_course_period'] = conflict_members['start_slot'].map(PERIOD_BY_START_SLOT)
    for period_key, group in conflict_members.groupby(period_key_columns, sort=False, dropna=False):
        session_ids = sorted({str(value) for value in group['session_id'].tolist()})
        related[tuple(period_key)] = ','.join(session_ids)
    conflict_days = conflict_periods.loc[:, day_key_columns].drop_duplicates()
    return ConflictResult(conflict_mask=conflict_mask, group_count=len(conflict_groups), day_count=len(conflict_days), related_session_ids=related)

def _empty_exclusion_frame() -> pd.DataFrame:
    """返回符合固定结构的空排除报告。"""
    return pd.DataFrame(columns=EXCLUSION_COLUMNS)

def _build_invalid_week_exclusions(invalid_week_rows: pd.DataFrame) -> pd.DataFrame:
    """为周范围无法展开的拆分记录生成追踪记录。"""
    if invalid_week_rows.empty:
        return _empty_exclusion_frame()
    return pd.DataFrame({'exclusion_type': 'invalid_week_range', 'exclusion_reason': EXCLUSION_REASONS['invalid_week_range'], 'class_name': invalid_week_rows['class_name'], 'week': pd.NA, 'day_of_week': invalid_week_rows['day'], 'session_id': invalid_week_rows['session_id'], 'course': invalid_week_rows['course'], 'start_slot': invalid_week_rows['start_slot'], 'end_slot': invalid_week_rows['end_slot'], 'raw_location': invalid_week_rows['raw_location'], 'related_session_ids': invalid_week_rows['session_id']}, columns=EXCLUSION_COLUMNS)

def build_exclusion_report(expanded_df: pd.DataFrame, invalid_week_rows: pd.DataFrame, unmatched_mask: pd.Series, conflict_result: ConflictResult) -> tuple[pd.DataFrame, pd.Series]:
    """为每条无效展开记录确定唯一的排除原因。"""
    invalid_class = expanded_df['class_name'].isna() | expanded_df['class_name'].eq('')
    invalid_day = ~expanded_df['_valid_day']
    invalid_slot = ~expanded_df['_valid_slot']
    unmapped_location = expanded_df['building_id'].isna()
    exclusion_type = pd.Series(pd.NA, index=expanded_df.index, dtype='string')
    for mask, error_type in ((invalid_class, 'invalid_class_token'), (invalid_day, 'invalid_day'), (invalid_slot, 'invalid_slot'), (unmapped_location, 'unmapped_location'), (unmatched_mask, 'unmatched_class'), (conflict_result.conflict_mask, 'class_schedule_conflict')):
        assignable = exclusion_type.isna() & mask
        exclusion_type.loc[assignable] = error_type
    excluded_mask = exclusion_type.notna()
    excluded = expanded_df.loc[excluded_mask].copy()
    selected_types = exclusion_type.loc[excluded_mask]
    related_ids: list[str] = []
    for row, error_type in zip(excluded.itertuples(index=False), selected_types.tolist(), strict=True):
        if error_type == 'class_schedule_conflict':
            period_key = (row.class_name, row.week, row.day_of_week, PERIOD_BY_START_SLOT[row.start_slot])
            related_ids.append(conflict_result.related_session_ids.get(period_key, str(row.session_id)))
        else:
            related_ids.append(str(row.session_id))
    expanded_exclusions = pd.DataFrame({'exclusion_type': selected_types.to_numpy(), 'exclusion_reason': selected_types.map(EXCLUSION_REASONS).to_numpy(), 'class_name': excluded['class_name'].to_numpy(), 'week': excluded['week'].to_numpy(), 'day_of_week': excluded['day_of_week'].to_numpy(), 'session_id': excluded['session_id'].to_numpy(), 'course': excluded['course'].to_numpy(), 'start_slot': excluded['start_slot'].to_numpy(), 'end_slot': excluded['end_slot'].to_numpy(), 'raw_location': excluded['raw_location'].to_numpy(), 'related_session_ids': related_ids}, columns=EXCLUSION_COLUMNS)
    invalid_week_exclusions = _build_invalid_week_exclusions(invalid_week_rows)
    all_exclusions = pd.concat([invalid_week_exclusions, expanded_exclusions], ignore_index=True).loc[:, list(EXCLUSION_COLUMNS)]
    return (all_exclusions, excluded_mask)

def build_valid_timeline(expanded_df: pd.DataFrame, excluded_mask: pd.Series, class_student_counts: pd.Series) -> pd.DataFrame:
    """筛选有效展开记录并关联宿舍统计的班级人数。"""
    valid = expanded_df.loc[~excluded_mask].copy()
    valid['student_count'] = valid['class_name'].map(class_student_counts).astype('int64')
    for column in ('week', 'day_of_week', 'start_week', 'end_week', 'start_slot', 'end_slot'):
        valid[column] = valid[column].astype('int64')
    return valid

def assign_next_courses(valid_df: pd.DataFrame) -> pd.DataFrame:
    """只关联同一时段内符合规则的紧接课程。"""
    current = valid_df.copy()
    current['_timeline_row_order'] = range(len(current))
    current['_expected_next_start_slot'] = current['end_slot'].map(DIRECT_NEXT_START_BY_END)
    candidates = valid_df.loc[:, ['class_name', 'week', 'day_of_week', 'start_slot', 'session_id', 'building_id', 'building_name']].rename(columns={'start_slot': '_next_start_slot', 'session_id': 'next_session_id', 'building_id': 'next_building_id', 'building_name': 'next_building_name'})
    result = current.merge(candidates, left_on=['class_name', 'week', 'day_of_week', '_expected_next_start_slot'], right_on=['class_name', 'week', 'day_of_week', '_next_start_slot'], how='left', sort=False, validate='many_to_one')
    return result.sort_values('_timeline_row_order', kind='mergesort')

def assign_movement_types(timeline_df: pd.DataFrame) -> pd.DataFrame:
    """根据下一门连续课程的关系分类课后流向。"""
    result = timeline_df.copy()
    result['movement_type'] = 'return_dormitory'
    has_next = result['next_session_id'].notna()
    same_building = has_next & result['building_id'].eq(result['next_building_id'])
    result.loc[same_building, 'movement_type'] = 'same_building'
    result.loc[has_next & ~same_building, 'movement_type'] = 'next_building'
    return result

def validate_timeline(timeline_df: pd.DataFrame, expanded_df: pd.DataFrame, expanded_exclusion_count: int, class_student_counts: pd.Series) -> list[dict[str, str]]:
    """校验时间线主键、人数、流向、时间和记录守恒。"""
    issues: list[dict[str, str]] = []
    primary_columns = ['class_name', 'week', 'day_of_week', 'start_slot']
    duplicate_primary = timeline_df.duplicated(primary_columns, keep=False)
    if bool(duplicate_primary.any()):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='class_name|week|day_of_week|start_slot', error_type='duplicate_timeline_key', error_message=f'正式时间线存在 {int(duplicate_primary.sum())} 条重复主键记录', action='stop'))
    counts = timeline_df['student_count']
    if not is_integer_dtype(counts.dtype) or counts.isna().any() or (not bool(counts.gt(0).all())):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='student_count', error_type='invalid_student_count', error_message='正式时间线 student_count 必须全部为正整数', action='stop'))
    expected_counts = timeline_df['class_name'].map(class_student_counts)
    if not counts.equals(expected_counts.astype(counts.dtype)):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='student_count', error_type='class_count_mismatch', error_message='正式时间线班级人数与宿舍分布汇总不一致', action='stop'))
    if not set(timeline_df['movement_type']).issubset(MOVEMENT_TYPES):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='movement_type', error_type='invalid_movement_type', error_message='正式时间线包含不允许的 movement_type', action='stop'))
    next_mask = timeline_df['movement_type'].eq('next_building')
    same_mask = timeline_df['movement_type'].eq('same_building')
    return_mask = timeline_df['movement_type'].eq('return_dormitory')
    if bool((next_mask & (timeline_df['next_building_id'].isna() | timeline_df['building_id'].eq(timeline_df['next_building_id']))).any()):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='', error_type='invalid_movement_relation', error_message='next_building 记录缺少下一教学楼或教学楼未发生变化', action='stop'))
    if bool((same_mask & (timeline_df['next_building_id'].isna() | timeline_df['building_id'].ne(timeline_df['next_building_id']))).any()):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='', error_type='invalid_movement_relation', error_message='same_building 记录缺少下一教学楼或教学楼不一致', action='stop'))
    if bool((return_mask & timeline_df[['next_session_id', 'next_building_id', 'next_building_name']].notna().any(axis=1)).any()):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='', error_type='invalid_movement_relation', error_message='return_dormitory 记录的下一课程字段必须为空', action='stop'))
    has_next = next_mask | same_mask
    if bool((has_next & ~pd.Series(list(zip(timeline_df['end_slot'], timeline_df['_next_start_slot'], strict=True)), index=timeline_df.index).isin(DIRECT_TRANSITIONS)).any()):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='', error_type='invalid_next_slot', error_message='直接下一课程不属于 2→3 或 6→7 的阶段内衔接', action='stop'))
    forbidden_direct = has_next & ~timeline_df['end_slot'].isin([2, 6])
    if bool(forbidden_direct.any()):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='', error_type='invalid_period_transition', error_message='end_slot 为 2、6 以外的课程不得直接流向下一课程', action='stop'))
    forced_returns = timeline_df['end_slot'].isin([4, 8, 10])
    if bool((forced_returns & ~return_mask).any()):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='', error_type='invalid_period_transition', error_message='end_slot 为 4、8、10 的课程必须返回宿舍', action='stop'))
    if not timeline_df['start_time'].equals(timeline_df['start_slot'].map(START_TIME_MAP)) or not timeline_df['end_time'].equals(timeline_df['end_slot'].map(END_TIME_MAP)):
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='', error_type='time_mapping_mismatch', error_message='课程节次与正式时间字典不一致', action='stop'))
    if timeline_df[['building_id', 'building_name']].isna().any().any():
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='', error_type='unmapped_location', error_message='正式时间线仍存在未映射的课程地点', action='stop'))
    if len(expanded_df) != len(timeline_df) + expanded_exclusion_count:
        issues.append(make_issue(stage='class_schedule_timeline', record_type='schedule_timeline', source_id='', error_type='record_count_mismatch', error_message=f'展开记录不守恒：展开 {len(expanded_df)}，正式输出 {len(timeline_df)}，展开排除 {expanded_exclusion_count}', action='stop'))
    return issues

def finalize_timeline(timeline_df: pd.DataFrame) -> pd.DataFrame:
    """选择固定输出字段并按要求稳定排序。"""
    final = timeline_df.loc[:, list(OUTPUT_COLUMNS)].sort_values(['week', 'day_of_week', 'class_name', 'start_slot', 'session_id'], kind='mergesort', ignore_index=True)
    return final

def build_validation_exclusions(exclusion_df: pd.DataFrame) -> pd.DataFrame:
    """将每条排除记录转换为可幂等写入的校验报告记录。"""

    def value_text(value: object) -> str:
        return '' if pd.isna(value) else str(value)
    source_ids = ['|'.join([value_text(row.session_id), value_text(row.class_name), value_text(row.week), value_text(row.day_of_week)]) for row in exclusion_df.itertuples(index=False)]
    return pd.DataFrame({'stage': STAGE_NAME, 'record_type': 'schedule_timeline', 'source_id': source_ids, 'error_type': exclusion_df['exclusion_type'], 'error_message': exclusion_df['exclusion_reason'], 'action': 'exclude'}, columns=VALIDATION_COLUMNS)
