"""执行和校验临时计算，平台只发布快照，本地另存调度和审计结果。"""
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import uuid

from campus_traffic.file_io import atomic_files, filesystem_path, sha256_file
from campus_traffic.visualization.read_visualization_inputs import SNAPSHOT_FILES, read_json
from campus_traffic.visualization.validate_snapshot import validate_snapshot
from .build_stage_plan import build_application_stage_plan
from .execute_stage import StageExecutionError, execute_stage
from .validate_run import validate_application_run


class PipelineRunError(RuntimeError):
    pass


@dataclass(frozen=True)
class RunResult:
    run_id: str
    run_dir: Path
    snapshot_dir: Path


def _check_environment():
    if sys.version_info < (3, 12):
        raise RuntimeError('需要 Python 3.12 或更高版本')
    for name in ('pandas', 'numpy', 'openpyxl', 'xlrd', 'matplotlib'):
        try:
            version(name)
        except PackageNotFoundError as error:
            raise RuntimeError(f'缺少运行依赖：{name}') from error
    spec = find_spec('fealpy')
    if spec is None or not spec.origin:
        raise RuntimeError('缺少真实 FEALPy 依赖')


def _publish_run_snapshot(source: Path, completed: Path, input_hashes, config):
    filesystem_path(completed.parent).mkdir(parents=True, exist_ok=True)
    # 工作目录和结果目录可能位于不同文件系统，先复制到结果文件系统再发布。
    with TemporaryDirectory(prefix='.publishing-', dir=filesystem_path(completed.parent, force=True)) as folder:
        staged_run = completed.parent / Path(folder).name / completed.name
        snapshot = staged_run / 'visualization'
        filesystem_path(snapshot).mkdir(parents=True)
        for name in SNAPSHOT_FILES:
            shutil.copyfile(filesystem_path(source / name), filesystem_path(snapshot / name))
        validate_snapshot(snapshot)
        if read_json(snapshot / 'snapshot.json')['source_run_id'] != completed.name:
            raise ValueError('快照来源与运行编号不符')
        from campus_traffic.contracts import PROFILE, SEMESTER, WEEKS, SERVICE_WINDOWS
        local = staged_run / 'reports'
        root = source.parent
        shutil.copytree(root / 'base_data/preprocessing/reports', local)
        shutil.copytree(root / 'scheduling/v6', staged_run / 'v6')
        demand = root / 'demand/scenarios' / config.scenario.id
        for name in ('non_service_flows.csv', 'demand_conservation_report.csv'):
            shutil.copyfile(demand / name, local / name)
        shutil.copyfile(root / 'scheduling/allocation/line_demand_by_time.csv', local / 'line_demand_by_time.csv')
        parameters = dict(semester=SEMESTER, weeks=WEEKS, windows=SERVICE_WINDOWS, slots=PROFILE['slots'],
                          sha256=input_hashes, model=config.model.snapshot(), scenario=config.snapshot()['scenario'],
                          scheduling=config.scheduling.snapshot())
        (local / 'parameters.json').write_text(json.dumps(parameters, ensure_ascii=False, indent=2), encoding='utf8')
        os.rename(filesystem_path(staged_run), filesystem_path(completed))


def _publish_task_snapshot(source: Path, storage: Path):
    # SNAPSHOT_FILES ends with the manifest, which is published after its data files.
    destinations = tuple(storage / name for name in SNAPSHOT_FILES)
    for path in destinations:
        if filesystem_path(path).is_dir():
            raise IsADirectoryError(f'快照文件位置已被目录占用：{path}')
    with atomic_files(destinations) as temporary:
        for name, path in zip(SNAPSHOT_FILES, temporary, strict=True):
            shutil.copyfile(filesystem_path(source / name), filesystem_path(path))


def run_application(config, *, task_storage: Path | None = None) -> RunResult:
    _check_environment()
    inputs = config.snapshot()['inputs']
    input_hashes = {name: sha256_file(Path(path)) for name, path in inputs.items()}
    for name, path in inputs.items():
        if input_hashes[name] != config.source_hashes[Path(path)]:
            raise PipelineRunError(f'配置解析后来源输入发生变化：{path}')
    digest = hashlib.sha256(json.dumps(input_hashes, sort_keys=True).encode()).hexdigest()
    timestamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    run_id = f'{timestamp}-{digest[:8]}-{uuid.uuid4().hex[:8]}'
    completed = config.output_root / 'completed' / run_id
    snapshot_dir = completed / 'visualization'
    if task_storage is not None:
        completed = snapshot_dir = task_storage
    environment = {**os.environ, 'PYTHONUTF8': '1', 'PYTHONDONTWRITEBYTECODE': '1'}

    with TemporaryDirectory(prefix='campus-run-') as workspace:
        staging = Path(workspace) / run_id
        staging.mkdir()
        log_path = staging / 'logs' / 'pipeline.log'
        current = 'initialize_run'
        try:
            records = []
            for stage in build_application_stage_plan(config, staging, include_convergence_plot=False):
                current = stage.name
                records.append(execute_stage(stage, log_path, environment))
            current = 'cross_stage_validation'
            validate_application_run(config, staging, include_convergence_plot=False)
            for name, path in inputs.items():
                if sha256_file(Path(path)) != input_hashes[name]:
                    raise ValueError(f'运行期间输入发生变化：{name}')
            for stage in records:
                for record in stage['outputs']:
                    if sha256_file(staging / record['path']) != record['sha256']:
                        raise ValueError(f'验收期间产物发生变化：{record["path"]}')
            current = 'publish_snapshot'
            if task_storage is None:
                _publish_run_snapshot(staging / 'visualization', completed, input_hashes, config)
            else:
                _publish_task_snapshot(staging / 'visualization', task_storage)
        except Exception as error:
            message = f'阶段 {current} 失败：{error}'
            if isinstance(error, StageExecutionError) and filesystem_path(log_path).is_file():
                with filesystem_path(log_path).open(encoding='utf-8', errors='replace') as log:
                    message += '\n' + ''.join(deque(log, maxlen=30)).rstrip()
            raise PipelineRunError(message) from error

    return RunResult(run_id, completed, snapshot_dir)
