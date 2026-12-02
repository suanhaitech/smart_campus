"""统一管理运行目录、清单及成功运行指针的唯一生命周期实现。"""
from __future__ import annotations
from campus_traffic.file_io import filesystem_path
import hashlib
import importlib.metadata
import json
import os
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .build_stage_plan import build_application_stage_plan
from .execute_stage import StageExecutionError, artifact_record, execute_stage, sha256_file, utc_now
from .validate_run import validate_application_run

class PipelineRunError(RuntimeError):
    def __init__(self, message: str, run_dir: Path | None = None):
        self.run_dir = run_dir
        super().__init__(message)

@dataclass(frozen=True)
class RunResult:
    run_id: str
    run_dir: Path
    manifest_path: Path


from .execute_stage import write_manifest


def environment_info() -> dict:
    if sys.version_info < (3, 12):
        raise RuntimeError('需要 Python 3.12 或更高版本')
    packages = {}
    required = ['pandas', 'numpy', 'openpyxl', 'xlrd', 'matplotlib']
    for name in required:
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError as error:
            raise RuntimeError(f'缺少运行依赖：{name}') from error
    from importlib.util import find_spec
    import subprocess
    spec=find_spec('fealpy')
    if spec is None or not spec.origin:raise RuntimeError('缺少真实 FEALPy 依赖')
    source=Path(spec.origin).resolve()
    files={str(p.relative_to(source.parent)):sha256_file(p) for p in sorted(source.parent.rglob('*.py'))}
    git_root=source.parent.parent
    def git(*args):
        if not (filesystem_path(git_root / '.git')).exists():
            return None
        try:
            result=subprocess.run(('git','-C',str(git_root),*args),capture_output=True,text=True)
        except OSError:
            return None
        return result.stdout.strip() if result.returncode==0 else None
    try:
        distribution=importlib.metadata.distribution('fealpy')
        version=distribution.version
        installation=json.loads(distribution.read_text('direct_url.json') or '{}')
    except (importlib.metadata.PackageNotFoundError, OSError, ValueError):
        version=None
        installation={}
    packages['fealpy']={
        'path':str(source),
        'version':version,
        'commit':installation.get('vcs_info',{}).get('commit_id') or git('rev-parse','HEAD'),
        'worktree_status':git('status','--short'),
        'installation':installation,
        'source_files':files,
    }
    package = Path(__file__).resolve().parents[1]
    fingerprints = {p.relative_to(package).as_posix(): sha256_file(p) for p in sorted(package.rglob('*.py'))}
    digest = hashlib.sha256(json.dumps(fingerprints, sort_keys=True).encode()).hexdigest()
    return {'python': sys.version, 'python_executable': sys.executable, 'packages': packages, 'source_code_sha256': digest, 'source_files': fingerprints}


@dataclass(frozen=True)
class RunDescription:
    kind: str
    contract_field: str
    contract_version: int = 1


def _run(config, description: RunDescription, *, include_convergence_plot: bool) -> RunResult:
    for path, digest in getattr(config,'source_hashes',{}).items():
        if sha256_file(path)!=digest:
            raise RuntimeError(f'配置解析后来源输入发生变化：{path}')
    environment = environment_info()
    snapshot = config.snapshot()
    input_records = {name: artifact_record(Path(path), config.config_path.parent) for name, path in snapshot['inputs'].items()}
    digest = hashlib.sha256(json.dumps({k: v['sha256'] for k, v in input_records.items()}, sort_keys=True).encode()).hexdigest()
    root = config.output_root / description.kind
    for name in ['.staging', 'completed', 'failed']:
        (filesystem_path(root / name)).mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + digest[:8] + '-' + uuid.uuid4().hex[:8]
    staging = root / '.staging' / run_id
    filesystem_path(staging).mkdir()
    manifest = {'schema_version': 1, description.contract_field: description.contract_version, 'pipeline_kind': description.kind, 'run_id': run_id, 'status': 'running', 'started_at': utc_now(), 'completed_at': None, 'config': snapshot, 'inputs': input_records, 'input_digest': digest, 'environment': environment, 'stages': []}
    if getattr(config,'config_source',None) is not None:
        manifest['config_source']=config.config_source
    current = 'initialize_run'
    try:
        write_manifest(staging / 'manifest.json', manifest)
        child_environment = {**os.environ, 'PYTHONUTF8': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
        stages = build_application_stage_plan(config, staging, include_convergence_plot=include_convergence_plot)
        for stage in stages:
            current = stage.name
            try:
                manifest['stages'].append(execute_stage(stage, staging / 'logs/pipeline.log', child_environment))
            except StageExecutionError as error:
                manifest['stages'].append(error.record)
                raise
            write_manifest(staging / 'manifest.json', manifest)
        current = 'cross_stage_validation'
        manifest['metrics'] = validate_application_run(config, staging, include_convergence_plot=include_convergence_plot)
        for name, path in snapshot['inputs'].items():
            if sha256_file(Path(path)) != input_records[name]['sha256']:
                raise ValueError(f'运行期间输入发生变化：{name}')
        for stage in manifest['stages']:
            for record in stage['outputs']:
                if sha256_file(staging / record['path']) != record['sha256']:
                    raise ValueError(f'验收期间产物发生变化：{record["path"]}')
        manifest['stages'].append({'name': current, 'status': 'complete', 'completed_at': utc_now()})
        manifest.update(status='complete', completed_at=utc_now())
        scan_root = filesystem_path(staging, force=True)
        manifest['outputs'] = [artifact_record(staging / p.relative_to(scan_root), staging) for p in sorted(scan_root.rglob('*')) if p.is_file() and p.name != 'manifest.json']
        write_manifest(staging / 'manifest.json', manifest)
        completed = root / 'completed' / run_id
        os.replace(filesystem_path(staging), filesystem_path(completed))
        write_manifest(root / 'latest.json', {'schema_version': 1, 'pipeline_kind': description.kind, 'run_id': run_id, 'path': str(completed), 'manifest_sha256': sha256_file(completed / 'manifest.json'), 'completed_at': manifest['completed_at']})
        return RunResult(run_id, completed, completed / 'manifest.json')
    except Exception as error:
        if not filesystem_path(staging).exists():
            raise PipelineRunError(f'运行产物已完成，但成功指针更新失败：{error}', root / 'completed' / run_id) from error
        manifest.update(status='failed', completed_at=utc_now(), failure={'stage': current, 'message': str(error)})
        if not any(s['name'] == current and s['status'] == 'failed' for s in manifest['stages']):
            manifest['stages'].append({'name': current, 'status': 'failed', 'completed_at': utc_now()})
        try:
            write_manifest(staging / 'manifest.json', manifest)
            failed = root / 'failed' / run_id
            os.replace(filesystem_path(staging), filesystem_path(failed))
        except OSError as archive_error:
            raise PipelineRunError(f'{error}；失败记录归档失败：{archive_error}', staging) from error
        raise PipelineRunError(str(error), failed) from error


def run_application(config, *, include_convergence_plot=True):
    return _run(config, RunDescription('application', 'application_contract_version', 2),
                include_convergence_plot=include_convergence_plot)
