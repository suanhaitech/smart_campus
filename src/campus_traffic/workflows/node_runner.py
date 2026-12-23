"""Local CGraph adapters. Run each stage in a clean application interpreter."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


def run_worker(stage, inputs):
    source = Path(__file__).resolve().parents[2]
    start = time.monotonic()
    print(f"{stage} 开始", flush=True)
    with TemporaryDirectory() as folder:
        request = Path(folder) / "inputs.json"
        result = Path(folder) / "outputs.json"
        request.write_text(json.dumps(inputs, default=os.fspath), encoding="utf8")
        subprocess.run([sys.executable, "-m", "campus_traffic.workflows.serial_stages",
                        stage, str(request), str(result)], cwd=source, check=True,
                       env={**os.environ, "PYTHONPATH": str(source), "PYTHONUTF8": "1"})
        outputs = json.loads(result.read_text(encoding="utf8"))
    print(f"{stage} 完成 {time.monotonic()-start:.2f} s", flush=True)
    return outputs
