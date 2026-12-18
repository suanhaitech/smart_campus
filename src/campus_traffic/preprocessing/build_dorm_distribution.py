from __future__ import annotations
import pandas as pd
from pandas.api.types import is_integer_dtype
from campus_traffic.preprocessing.diagnostics import make_issue
REQUIRED_COLUMNS = ('班级', '楼栋名称')
OUTPUT_COLUMNS = ('class_name', 'dormitory_name', 'student_count')
OUTPUT_GROUP_COLUMNS = ('class_name', 'dormitory_name')

def validate_input_schema(student_df: pd.DataFrame) -> list[dict]:
    """报告缺失的必需源列。"""
    return [make_issue(stage='class_dorm_distribution', record_type='column', source_id=column, error_type='missing_required_column', error_message=f'缺少必要字段：{column}', action='停止处理，修正源数据或运行参数后重试') for column in REQUIRED_COLUMNS if column not in student_df.columns]

def validate_required_values(student_df: pd.DataFrame, expected_dormitories: frozenset[str] | None) -> list[dict]:
    """校验必需字段的空值和配置的分类取值集合。"""
    issues: list[dict] = []
    for column in REQUIRED_COLUMNS:
        missing_count = int(student_df[column].isna().sum())
        if missing_count:
            issues.append(make_issue(stage='class_dorm_distribution', record_type='column_summary', source_id=column, error_type='missing_required_value', error_message=f'字段“{column}”存在 {missing_count} 条真正的空值', action='停止处理；在源数据中确认并修正空值后重试'))
    dormitory_counts = student_df['楼栋名称'].value_counts(dropna=True)
    for value, count in dormitory_counts.items():
        if value not in expected_dormitories:
            issues.append(make_issue(stage='class_dorm_distribution', record_type='unexpected_value_summary', source_id=str(value), error_type='unexpected_dormitory', error_message=f'发现预期集合外的宿舍值“{value}”，共 {int(count)} 条记录', action='停止处理；核对源数据或调整集中配置的预期值后重试'))
    return issues

def build_class_dorm_distribution(student_df: pd.DataFrame) -> pd.DataFrame:
    """统计每个班级、和宿舍组合的源记录数。"""
    result = student_df.loc[:, list(REQUIRED_COLUMNS)].groupby(list(REQUIRED_COLUMNS), dropna=False, sort=False).size().reset_index(name='student_count').rename(columns={'班级': 'class_name', '楼栋名称': 'dormitory_name'})
    result['student_count'] = result['student_count'].astype('int64')
    return result.loc[:, list(OUTPUT_COLUMNS)].sort_values(list(OUTPUT_GROUP_COLUMNS), kind='mergesort', ignore_index=True)

def validate_distribution(student_df: pd.DataFrame, distribution_df: pd.DataFrame) -> list[dict]:
    """校验唯一性、正整数人数和人数守恒。"""
    issues: list[dict] = []
    duplicate_mask = distribution_df.duplicated(subset=list(OUTPUT_GROUP_COLUMNS), keep=False)
    duplicate_count = int(duplicate_mask.sum())
    if duplicate_count:
        issues.append(make_issue(stage='class_dorm_distribution', record_type='output_summary', source_id='', error_type='duplicate_output_group', error_message=f'输出中有 {duplicate_count} 行属于重复的班级、宿舍组合', action='停止处理；检查聚合逻辑后重试'))
    count_series = distribution_df['student_count']
    counts_are_valid = is_integer_dtype(count_series.dtype) and (not count_series.isna().any()) and bool(count_series.gt(0).all())
    if not counts_are_valid:
        issues.append(make_issue(stage='class_dorm_distribution', record_type='output_summary', source_id='', error_type='invalid_student_count', error_message='student_count 必须全部为非空且大于 0 的整数', action='停止处理；检查聚合与类型转换逻辑后重试'))
    input_total = int(len(student_df))
    output_total = int(count_series.sum()) if not count_series.isna().any() else -1
    if input_total != output_total:
        issues.append(make_issue(stage='class_dorm_distribution', record_type='output_summary', source_id='', error_type='total_count_mismatch', error_message=f'人数总计不守恒：输入 {input_total}，输出合计 {output_total}', action='停止处理；检查分组统计逻辑后重试'))
    input_class_counts = student_df.groupby('班级', dropna=False, sort=False).size()
    output_class_counts = distribution_df.groupby('class_name', dropna=False, sort=False)['student_count'].sum()
    all_classes = input_class_counts.index.union(output_class_counts.index)
    for class_name in all_classes:
        input_count = int(input_class_counts.get(class_name, 0))
        output_count = int(output_class_counts.get(class_name, 0))
        if input_count != output_count:
            issues.append(make_issue(stage='class_dorm_distribution', record_type='class_summary', source_id=str(class_name), error_type='class_count_mismatch', error_message=f'班级人数不守恒：输入 {input_count}，输出宿舍合计 {output_count}', action='停止处理；检查该班级的分组统计逻辑后重试'))
    return issues

def build_class_dorm_totals(dorm_df: pd.DataFrame) -> pd.DataFrame:
    """将记录汇总为精确的班级与宿舍人数。"""
    totals = dorm_df.groupby(['class_name', 'dormitory_name'], sort=False, dropna=False)['student_count'].sum().reset_index()
    totals['student_count'] = totals['student_count'].astype('int64')
    return totals


def normalize_students(students, zones):
    """只保留行政班与唯一匹配的宿舍区。"""
    if '学号' in students:
        ids = students['学号'].astype('string').str.strip()
        if ids.fillna('').eq('').any() or ids.duplicated().any():
            raise ValueError('学生表学号缺失或重复')
    result = students.loc[:, list(REQUIRED_COLUMNS)].copy()
    def zone(name):
        if pd.isna(name) or name in zones:
            return name
        matches = [z for z in zones if name.startswith(z)]
        return matches[0] if len(matches) == 1 else name
    result['楼栋名称'] = result['楼栋名称'].map(zone)
    return result
