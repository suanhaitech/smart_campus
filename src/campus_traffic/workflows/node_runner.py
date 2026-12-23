"""Launch isolated workers for the local runner and synchronous CGraph hosts."""
from contextvars import ContextVar
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import uuid


def worker_context(stage, inputs, package):
    task = os.environ.get("CAMPUS_TASK_ROOT")
    token = os.environ.get("CAMPUS_RUN_ID")
    if task or token:
        if not (task and token):
            raise ValueError("任务目录与运行编号必须同时提供")
        return task, token, None
    # run_path reloads this file at each node. Share only the ContextVar on
    # the catalog namespace, never per-task values in the host environment.
    if not package:
        raise RuntimeError("请通过 CGraph 注册并运行节点，或提供完整的任务上下文")
    context = vars(sys.modules[package]).setdefault(
        "_campus_run", ContextVar("campus_run", default=None))
    if stage == "preprocessing":
        context.set(None)
        storage = inputs.get("storage")
        if not storage or not Path(storage).is_dir():
            raise ValueError("N01 需要连接开始节点的 storage 任务目录")
        return str(Path(storage).resolve(strict=True)), uuid.uuid4().hex, context
    previous = context.get()
    context.set(None)
    if not previous or previous[0] != stage:
        raise RuntimeError(f"{stage} 缺少同一执行上下文的上游节点，请从 N01 重新运行")
    return previous[1], previous[2], context


def run_worker(stage, inputs, package):
    source = Path(__file__).resolve().parents[2]
    task, token, context = worker_context(stage, inputs, package)
    env = dict(os.environ, PYTHONPATH=str(source), PYTHONUTF8="1",
               CAMPUS_TASK_ROOT=task, CAMPUS_RUN_ID=token)
    if context is not None:
        env["CAMPUS_WORKER_CLEANUP"] = "1"
    else:
        env.pop("CAMPUS_WORKER_CLEANUP", None)
    start = time.monotonic()
    print(f"{stage} 开始", flush=True)
    with TemporaryDirectory() as folder:
        request = Path(folder) / "inputs.json"
        result = Path(folder) / "outputs.json"
        request.write_text(json.dumps(inputs, default=os.fspath), encoding="utf8")
        try:
            subprocess.run([sys.executable, "-m", "campus_traffic.workflows.serial_stages",
                            stage, str(request), str(result)], cwd=source, check=True,
                           env=env, stderr=subprocess.PIPE, text=True, encoding="utf8", errors="replace")
        except subprocess.CalledProcessError as error:
            detail = (error.stderr or "").strip().splitlines()
            reason = detail[-1][:1000] if detail else "子进程未返回错误详情"
            raise RuntimeError(f"{stage} 执行失败（退出码 {error.returncode}）：{reason}") from None
        outputs = json.loads(result.read_text(encoding="utf8"))
    if context is not None and stage != "fleet_allocation":
        following = "demand_prediction" if stage == "preprocessing" else "fleet_allocation"
        context.set((following, task, token))
    print(f"{stage} 完成 {time.monotonic()-start:.2f} s", flush=True)
    return outputs
