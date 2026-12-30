"""排课输入表的路径解析与读取。"""

from pathlib import Path

import pandas as pd
from openpyxl import Workbook, load_workbook


# 同名文件按此顺序选择，显式后缀始终优先。
TABLE_SUFFIXES = (".xlsx", ".xls", ".csv")


def resolve_table_path(filepath: str | Path) -> Path:
    """在指定目录查找同名表格，保留文件名中的点和版本号。"""
    path = Path(filepath)
    if path.suffix.lower() in TABLE_SUFFIXES:
        if path.is_file():
            return path
        raise FileNotFoundError(f"找不到表格文件 {path}")

    if path.is_file():
        raise ValueError(f"不支持的表格格式 {path.suffix}，支持 {', '.join(TABLE_SUFFIXES)}")

    if path.parent.is_dir():
        candidates = [
            item for item in path.parent.iterdir()
            if item.suffix.lower() in TABLE_SUFFIXES
            and item.with_suffix("") == path and item.is_file()
        ]
        if candidates:
            return min(candidates, key=lambda p: (TABLE_SUFFIXES.index(p.suffix.lower()), p.name))

    raise FileNotFoundError(f"找不到表格 {path}，已查找后缀 {', '.join(TABLE_SUFFIXES)}")


def read_table(filepath: str | Path, **kwargs) -> pd.DataFrame:
    """按实际格式读取，CSV 兼容 UTF-8、带 BOM 的 UTF-8 和 GBK。"""
    path = resolve_table_path(filepath)
    if path.suffix.lower() == ".csv":
        try:
            return pd.read_csv(path, encoding="utf-8-sig", **kwargs)
        except UnicodeDecodeError:
            return pd.read_csv(path, encoding="gbk", **kwargs)

    return pd.read_excel(path, **kwargs)


def load_task_workbook(filepath: str | Path) -> Workbook:
    """回填保留原 xlsx 模板，xls 和 csv 只将原始单元格值转入新工作簿。"""
    path = resolve_table_path(filepath)
    if path.suffix.lower() == ".xlsx":
        return load_workbook(path)

    rows = read_table(path, header=None, dtype=object, keep_default_na=False)
    workbook = Workbook()
    sheet = workbook.active
    for i, row in enumerate(rows.itertuples(index=False, name=None), start=1):
        for j, value in enumerate(row, start=1):
            cell = sheet.cell(i, j, value)
            if isinstance(value, str):
                # CSV 中以等号开头的原文也应作为文本写出。
                cell.data_type = "s"
    return workbook
