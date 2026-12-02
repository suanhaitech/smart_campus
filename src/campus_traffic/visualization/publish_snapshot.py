"""校验完成态快照并显式切换地图指针。"""

from dataclasses import dataclass
from pathlib import Path
import os
import shutil
import tempfile
from campus_traffic.file_io import atomic_path, filesystem_path, sha256_file, write_json
from .read_visualization_inputs import SNAPSHOT_FILES, read_json
from .validate_snapshot import validate_snapshot


@dataclass(frozen=True)
class PublicationResult:
    snapshot_dir: Path
    manifest_path: Path


def publish_snapshot(completed_run, data_dir):
    run = Path(completed_run).resolve()
    data_dir = Path(data_dir).resolve()
    manifest = read_json(run / "manifest.json")
    if manifest.get("status") != "complete" or manifest.get("pipeline_kind") not in (
        "visualization",
        "application",
    ):
        raise ValueError("只允许发布完成态可视化或应用运行")
    kind = manifest["pipeline_kind"]
    if manifest.get(kind + "_contract_version") != 2:
        raise ValueError("运行契约版本非法")
    identifier = manifest["run_id"]
    import re

    if not isinstance(identifier, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_-]{0,100}", identifier
    ):
        raise ValueError("运行标识非法")
    source = run / "visualization"
    validate_snapshot(source)
    inventory = {r["path"]: r["sha256"] for r in manifest["outputs"]}
    for name in SNAPSHOT_FILES:
        if inventory.get("visualization/" + name) != sha256_file(source / name):
            raise ValueError("快照与完成态运行清单不符")
    for name, path in manifest["config"]["inputs"].items():
        if sha256_file(Path(path)) != manifest["inputs"][name]["sha256"]:
            raise ValueError("运行来源已变化")
    if data_dir == run or data_dir.is_relative_to(run) or run.is_relative_to(data_dir):
        raise ValueError("发布目录不能覆盖来源运行")
    snapshots = data_dir / "snapshots"
    filesystem_path(snapshots).mkdir(parents=True, exist_ok=True)
    target = snapshots / identifier
    if filesystem_path(target).exists():
        if not target.resolve().is_relative_to(snapshots.resolve()):
            raise ValueError("快照目录越界")
        validate_snapshot(target)
        if any(
            sha256_file(target / name) != sha256_file(source / name) for name in SNAPSHOT_FILES
        ):
            raise ValueError("同名快照内容冲突")
    else:
        temporary = Path(tempfile.mkdtemp(prefix=".publishing-", dir=filesystem_path(snapshots, force=True)))
        try:
            for name in SNAPSHOT_FILES:
                with atomic_path(temporary / name) as dest:
                    shutil.copyfile(filesystem_path(source / name), filesystem_path(dest))
            validate_snapshot(temporary)
            os.rename(filesystem_path(temporary), filesystem_path(target))
        finally:
            if filesystem_path(temporary).exists():
                shutil.rmtree(filesystem_path(temporary))
    snapshot = read_json(source / "snapshot.json")
    descriptor = {
        "schema_version": 1,
        "source_run_id": identifier,
        "source_manifest_sha256": sha256_file(run / "manifest.json"),
        "scenario_id": snapshot["scenario_id"],
        "artifacts": [
            {
                "target": (target / name).relative_to(data_dir).as_posix(),
                "sha256": sha256_file(target / name),
                "size": (filesystem_path(target / name)).stat().st_size,
            }
            for name in SNAPSHOT_FILES
        ],
    }
    write_json(target / "map-data-manifest.json", descriptor, allow_nan=False)
    write_json(data_dir / "map-data-manifest.json", descriptor, allow_nan=False)
    return PublicationResult(target, data_dir / "map-data-manifest.json")


def check_active_snapshot(data_dir):
    directory = Path(data_dir).resolve()
    manifest = read_json(directory / "map-data-manifest.json")
    if manifest.get("schema_version") != 1:
        raise ValueError("旧地图快照不再支持，请重新生成 V6 应用")
    records = manifest["artifacts"]
    names = {Path(r["target"]).name for r in records}
    expected = set(SNAPSHOT_FILES)
    if len(records) != len(expected) or names != expected:
        raise ValueError("活动快照产物不完整或重复")
    parents = set()
    for record in records:
        path = (directory / record["target"]).resolve()
        if (
            not path.is_relative_to(directory / "snapshots")
            or sha256_file(path) != record["sha256"]
            or filesystem_path(path).stat().st_size != record["size"]
        ):
            raise ValueError("活动快照路径或哈希非法")
        parents.add(path.parent)
    if len(parents) != 1:
        raise ValueError("活动快照混用了多个目录")
    parent = parents.pop()
    if parent.name != manifest["source_run_id"]:
        raise ValueError("活动快照运行标识不符")
    metrics = validate_snapshot(parent)
    if metrics["scenario_id"] != manifest["scenario_id"]:
        raise ValueError("活动快照情景不符")
    return metrics
