"""快照序列化与唯一产物清单。"""

import json
from campus_traffic.file_io import atomic_path, filesystem_path
from .read_visualization_inputs import VIEW_FILES, sha256


def write_json(path, value):
    with atomic_path(path) as temporary:
        filesystem_path(temporary).write_text(
            json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )


def write_snapshot(directory, inputs):
    demand = json.loads((filesystem_path(directory / "station-demand.json")).read_text(encoding="utf-8"))
    schedule = json.loads(
        (filesystem_path(directory / "v6-scheduling.json")).read_text(encoding="utf-8")
    )
    document = {
        "schema_version": 1,
        "source_run_id": inputs.source_run_id,
        "scenario_id": inputs.scenario_id,
        "allocation_method": inputs.allocation_method,
        "display_versions": {
            "demand": demand["schema_version"],
            "schedule": schedule["schema_version"],
        },
        "artifacts": [
            {
                "path": name,
                "sha256": sha256(directory / name),
                "size": (filesystem_path(directory / name)).stat().st_size,
            }
            for name in VIEW_FILES
        ],
    }
    write_json(directory / "snapshot.json", document)
    return document
