"""调度产物字段与原子序列化。"""

from campus_traffic.file_io import atomic_path, filesystem_path


def write_tables(directory, tables):
    filesystem_path(directory).mkdir(parents=True, exist_ok=True)
    for name, frame in tables.items():
        with atomic_path(directory / name) as temporary:
            frame.to_csv(temporary, index=False, encoding="utf-8-sig")


def write_text(path, value):
    with atomic_path(path) as temporary:
        filesystem_path(temporary).write_text(value, encoding="utf-8")
