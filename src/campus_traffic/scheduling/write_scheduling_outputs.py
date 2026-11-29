"""调度产物字段与原子序列化。"""

from __future__ import annotations
import pandas as pd
from campus_traffic.file_io import atomic_path, filesystem_path


def allocation_fields(prefix: str, allocation: tuple[int, int, int]) -> dict[str, int]:
    return {
        f"{prefix}_line_{line_id}_vehicles": allocation[line_id - 1]
        for line_id in range(1, 4)
    }


def select_representative_day(
    schedule: pd.DataFrame, fitness_column="baseline_fitness"
) -> tuple[int, int]:
    row = schedule.sort_values(
        [fitness_column, "week", "day_of_week"],
        ascending=[False, True, True],
        kind="stable",
    ).iloc[0]
    return (int(row["week"]), int(row["day_of_week"]))


def write_tables(directory, tables):
    filesystem_path(directory).mkdir(parents=True, exist_ok=True)
    for name, frame in tables.items():
        with atomic_path(directory / name) as temporary:
            frame.to_csv(temporary, index=False, encoding="utf-8-sig")


def write_text(path, value):
    with atomic_path(path) as temporary:
        filesystem_path(temporary).write_text(value, encoding="utf-8")
