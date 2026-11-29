"""执行一个明确的子进程阶段，并记录其产物。"""
from __future__ import annotations
import subprocess
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

@dataclass(frozen=True)
class Stage:
    name: str
    command: tuple[str, ...]
    cwd: Path
    inputs: tuple[Path, ...]
    outputs: tuple[Path, ...]

class StageExecutionError(RuntimeError):
    def __init__(self, message: str, record: dict):
        self.record = record
        super().__init__(message)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


from campus_traffic.file_io import sha256_file, filesystem_path


def artifact_record(path: Path, root: Path) -> dict:
    record = {'path': path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)}
    if filesystem_path(path).is_file():
        record.update(size=filesystem_path(path).stat().st_size, sha256=sha256_file(path))
    return record


def execute_stage(stage: Stage, log_path: Path, environment: dict[str, str]) -> dict:
    record = {'name': stage.name, 'command': list(stage.command), 'cwd': str(stage.cwd), 'started_at': utc_now(), 'status': 'running'}
    process_cwd = stage.cwd
    if os.name == 'nt' and len(str(stage.cwd.absolute())) >= 248:
        # CreateProcess 不接受超长工作目录；阶段命令已显式传入产物绝对路径。
        process_cwd = next(parent for parent in stage.cwd.absolute().parents if len(str(parent)) < 248 and filesystem_path(parent).is_dir())
        record['process_cwd'] = str(process_cwd)
    start = time.monotonic()
    filesystem_path(log_path.parent).mkdir(parents=True, exist_ok=True)
    print(f'开始阶段：{stage.name}', flush=True)
    try:
        missing = [str(p) for p in stage.inputs if not filesystem_path(p).is_file()]
        if missing:
            raise ValueError(f'阶段输入缺失：{missing}')
        record['inputs'] = [artifact_record(p, stage.cwd) for p in stage.inputs]
        with filesystem_path(log_path).open('a', encoding='utf-8') as log:
            log.write(f"\n[{record['started_at']}] {stage.name}\n{subprocess.list2cmdline(stage.command)}\n")
            log.flush()
            result = subprocess.run(stage.command, cwd=process_cwd, env=environment, stdout=log, stderr=subprocess.STDOUT, check=False)
        record['returncode'] = result.returncode
        if result.returncode:
            raise RuntimeError(f'阶段 {stage.name} 失败，退出码 {result.returncode}，详见 {log_path}')
        missing = [str(p) for p in stage.outputs if not filesystem_path(p).is_file()]
        if missing:
            raise ValueError(f'阶段未生成必需产物：{missing}')
        record['outputs'] = [artifact_record(p, stage.cwd) for p in stage.outputs]
        record['status'] = 'complete'
    except Exception as error:
        record.update(status='failed', message=str(error))
        raise StageExecutionError(str(error), record) from error
    finally:
        record.update(completed_at=utc_now(), duration_seconds=round(time.monotonic() - start, 6))
    print(f'阶段完成：{stage.name}', flush=True)
    return record


def write_manifest(path: Path, document: dict) -> None:
    import json
    from campus_traffic.file_io import atomic_path
    with atomic_path(path) as temporary:
        filesystem_path(temporary).write_text(json.dumps(document, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
