"""供业务产物与运行清单共用的原子文件发布机制。"""
from contextlib import contextmanager, ExitStack
from pathlib import Path
import json
import os
import tempfile


def filesystem_path(path, *, force=False):
    """仅在 Windows 文件系统边界使用扩展路径，不改变逻辑路径。"""
    path = Path(path)
    if os.name != 'nt':
        return path
    value = os.path.abspath(path)
    if value.startswith('\\\\?\\') or (len(value) < 248 and not force):
        return path
    return Path('\\\\?\\UNC\\' + value[2:] if value.startswith('\\\\') else '\\\\?\\' + value)


@contextmanager
def _temporary_path(destination, *, preserve_on_error=False):
    parent = filesystem_path(destination.parent, force=True)
    parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix='.tmp-', suffix=destination.suffix, dir=parent)
    os.close(descriptor)
    temporary = Path(name)
    cleanup = True
    try:
        yield temporary
    except BaseException:
        cleanup = not preserve_on_error
        raise
    finally:
        if cleanup:
            filesystem_path(temporary).unlink(missing_ok=True)

@contextmanager
def atomic_files(paths):
    paths = tuple(Path(p) for p in paths)
    if len(set(p.resolve() for p in paths)) != len(paths):
        raise ValueError('输出路径重复')
    with ExitStack() as stack:
        prepared = [stack.enter_context(_temporary_path(p)) for p in paths]
        yield prepared
        backups, published = [], []
        try:
            for destination in paths:
                if filesystem_path(destination).exists():
                    backup = stack.enter_context(_temporary_path(destination, preserve_on_error=True))
                    filesystem_path(backup).unlink()
                    _replace_file(destination, backup)
                    backups.append((backup, destination))
            for temporary, destination in zip(prepared, paths):
                _replace_file(temporary, destination)
                published.append(destination)
        except Exception:
            for destination in published:
                filesystem_path(destination).unlink(missing_ok=True)
            for backup, destination in reversed(backups):
                try:
                    _replace_file(backup, destination)
                except OSError as error:
                    raise OSError(f"回滚失败，备份保留于 {backup}，目标为 {destination}：{error}") from error
            raise

@contextmanager
def atomic_path(path):
    path = Path(path)
    with _temporary_path(path) as temporary:
        yield temporary
        _replace_file(temporary, path)


def write_json(path, value, *, allow_nan=True):
    with atomic_path(path) as temporary:
        filesystem_path(temporary).write_text(
            json.dumps(value, ensure_ascii=False, indent=2, allow_nan=allow_nan) + "\n",
            encoding="utf-8",
        )


def append_validation_report(report_path: Path, rows) -> None:
    import pandas as pd
    from campus_traffic.contracts import VALIDATION_COLUMNS, VALIDATION_IDENTITY_COLUMNS
    if filesystem_path(report_path).exists() and filesystem_path(report_path).stat().st_size:
        existing = pd.read_csv(filesystem_path(report_path), dtype=str, encoding='utf-8-sig')
        missing = [column for column in VALIDATION_COLUMNS if column not in existing.columns]
        if missing:
            raise ValueError('现有校验报告缺少字段：' + ', '.join(missing))
    else:
        existing = pd.DataFrame(columns=VALIDATION_COLUMNS)
    incoming = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows, columns=VALIDATION_COLUMNS)
    combined = pd.concat([existing, incoming.reindex(columns=existing.columns, fill_value='')], ignore_index=True)
    combined = combined.drop_duplicates(subset=list(VALIDATION_IDENTITY_COLUMNS), keep='first')
    with atomic_path(report_path) as temporary:
        combined.to_csv(temporary, index=False, encoding='utf-8-sig')


def _replace_file(source, destination):
    os.replace(filesystem_path(source), filesystem_path(destination))


def sha256_file(path: Path) -> str:
    import hashlib
    digest = hashlib.sha256()
    with filesystem_path(path).open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()
