from __future__ import annotations
from campus_traffic.file_io import filesystem_path
from typing import Sequence
from pathlib import Path
import pandas as pd
from campus_traffic.preprocessing.diagnostics import make_issue, PreprocessingError
from zipfile import BadZipFile

def load_schedule(input_path: Path, sheet_name: str) -> pd.DataFrame:
    """以文本形式读取 .xlsx 工作表，不改变源值。"""
    if not filesystem_path(input_path).is_file():
        raise PreprocessingError(make_issue(stage='course_location_filtering', record_type='schedule', source_id=str(input_path), error_type='input_file_not_found', error_message=f'输入文件不存在：{input_path}', action='stop'))
    try:
        with pd.ExcelFile(filesystem_path(input_path), engine='openpyxl') as excel_file:
            if sheet_name not in excel_file.sheet_names:
                available = ', '.join(excel_file.sheet_names)
                raise PreprocessingError(make_issue(stage='course_location_filtering', record_type='schedule', source_id=sheet_name, error_type='sheet_not_found', error_message=f'工作表不存在：{sheet_name}；可用工作表：{available}', action='stop'))
            return pd.read_excel(excel_file, sheet_name=sheet_name, dtype=str)
    except PreprocessingError:
        raise
    except (ImportError, OSError, ValueError, TypeError, KeyError, BadZipFile) as exc:
        row = make_issue(stage='course_location_filtering', record_type='schedule', source_id=str(input_path), error_type='excel_read_error', error_message=f'无法读取 Excel 文件：{input_path}；原因：{exc}', action='stop')
        raise PreprocessingError(row) from exc

def load_student_data(input_path: Path, sheet_name: str) -> pd.DataFrame:
    """加载指定的 .xls 或 .xlsx 工作表，不修改源值。"""
    if not filesystem_path(input_path).is_file():
        raise PreprocessingError(make_issue(stage='class_dorm_distribution', record_type='input_file', source_id=str(input_path), error_type='input_file_not_found', error_message=f'输入文件不存在：{input_path}', action='停止处理，修正源数据或运行参数后重试'))
    try:
        with pd.ExcelFile(filesystem_path(input_path), engine='xlrd' if input_path.suffix.lower() == '.xls' else 'openpyxl') as excel_file:
            if sheet_name not in excel_file.sheet_names:
                available = ', '.join(excel_file.sheet_names)
                raise PreprocessingError(make_issue(stage='class_dorm_distribution', record_type='worksheet', source_id=sheet_name, error_type='sheet_not_found', error_message=f'工作表不存在：{sheet_name}；可用工作表：{available}', action='停止处理，修正源数据或运行参数后重试'))
            return pd.read_excel(excel_file, sheet_name=sheet_name, dtype=str)
    except PreprocessingError:
        raise
    except (ImportError, OSError, ValueError, TypeError) as exc:
        issue = make_issue(stage='class_dorm_distribution', record_type='input_file', source_id=str(input_path), error_type='excel_read_error', error_message=f'无法读取 Excel 文件：{input_path}；原因：{exc}', action='停止处理，修正源数据或运行参数后重试')
        raise PreprocessingError(issue) from exc

def read_spatial_sheet(path: Path, columns: Sequence[str]) -> pd.DataFrame:
    from .build_spatial_catalogs import DataValidationError
    if not filesystem_path(path).is_file():
        raise DataValidationError(f'找不到源文件: {path}')
    frame = pd.read_excel(filesystem_path(path), sheet_name='Sheet1', engine='openpyxl').dropna(how='all').copy()
    frame.columns = [str(column).strip() for column in frame.columns]
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise DataValidationError(f"{path.name} 的 Sheet1 缺少字段: {'、'.join(missing)}")
    return frame.loc[:, list(columns)].copy()

def load_location_catalog(path: Path):
    import json
    from .match_locations import LocationCatalogError, parse_location_catalog
    try:
        payload = json.loads(filesystem_path(path).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as error:
        raise LocationCatalogError(f'无法读取地点目录 {path}：{error}') from error
    return parse_location_catalog(payload)


def read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(filesystem_path(path), dtype=str, encoding='utf-8-sig')
