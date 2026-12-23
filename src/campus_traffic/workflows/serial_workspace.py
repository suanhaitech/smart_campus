"""Run-scoped handoff. The runner supplies the trusted context independently of graph ports."""
import os
import re
from pathlib import Path

from campus_traffic.file_io import sha256_file, write_json
from campus_traffic.visualization.read_visualization_inputs import read_json
from .execute_stage import artifact_record

BASE = "base_data/manifest.json"
DEMAND = "demand/manifest.json"
STAGES = {BASE: "preprocessing", DEMAND: "demand"}


def workspace():
    task = Path(os.environ["CAMPUS_TASK_ROOT"]).resolve(strict=True)
    token = os.environ["CAMPUS_RUN_ID"]
    if not re.fullmatch("[a-f0-9]{32}", token):
        raise ValueError("无效运行编号")
    root = task / "_campus_traffic" / token
    if root.resolve() != root:
        raise ValueError("工作目录重定向")
    return root


def checked(root, name):
    path = root / name
    if (not name or Path(name).is_absolute() or ".." in Path(name).parts
            or path.resolve(strict=True) != path or not path.is_relative_to(root)
            or not path.is_file() or path.relative_to(root).as_posix() != name):
        raise ValueError(f"非法产物路径 {name}")
    return path


def publish(root, name, paths):
    items = []
    for path in sorted(paths):
        relative = path.relative_to(root).as_posix()
        record = artifact_record(checked(root, relative), root)
        items.append(dict(role=path.stem, **record))
    upstream = BASE if name == DEMAND else None
    data = dict(schema_version=1, run_id=root.name, stage=STAGES[name],
                upstream=upstream, artifacts=items)
    if upstream:
        data["upstream_sha256"] = sha256_file(root / BASE)
    write_json(root / name, data)
    return str(root / name)


def verify(root, name, port):
    path = checked(root, name)
    if Path(port).resolve(strict=True) != path:
        raise ValueError("清单不属于当前任务或阶段")
    data = read_json(path)
    upstream = BASE if name == DEMAND else None
    if (data["schema_version"], data["run_id"], data["stage"], data["upstream"]) != (
            1, root.name, STAGES[name], upstream):
        raise ValueError("清单版本、运行编号或阶段错误")
    if upstream:
        verify(root, BASE, root / BASE)
        if data["upstream_sha256"] != sha256_file(root / BASE):
            raise ValueError("上游清单已改变")
    seen = set()
    for item in data["artifacts"]:
        relative = item["path"]
        file = checked(root, relative)
        if relative in seen or item != dict(role=file.stem, **artifact_record(file, root)):
            raise ValueError(f"产物校验失败 {relative}")
        seen.add(relative)
    if not seen:
        raise ValueError("空清单")
    return seen
