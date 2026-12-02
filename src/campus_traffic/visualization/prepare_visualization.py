"""组合展示投影与落盘校验，不管理运行生命周期。"""
from campus_traffic.file_io import atomic_path, filesystem_path, sha256_file, write_json

from dataclasses import dataclass
from pathlib import Path
import shutil
from .read_visualization_inputs import (
    VisualizationInputs,
    SNAPSHOT_FILES,
    SPATIAL_FILES,
    VIEW_FILES,
    read_json,
    station_names,
)


@dataclass(frozen=True)
class VisualizationArtifacts:
    directory: Path

    @property
    def paths(self):
        return tuple(self.directory / name for name in SNAPSHOT_FILES)


def prepare_visualization(inputs: VisualizationInputs, output_dir):
    import pandas as pd
    from .build_demand_views import normalize_deterministic, build_deterministic_dataset
    from .build_schedule_views import build_dataset

    output = Path(output_dir).resolve()
    for path in (
        *inputs.paths,
        inputs.preprocessing_run,
        inputs.demand_dir,
        inputs.scheduling_dir,
    ):
        path = Path(path).resolve()
        if path == output or path.is_relative_to(output) or output.is_relative_to(path):
            raise ValueError("展示输出不能覆盖或嵌套来源")
    if inputs.allocation_method not in ("od_direct_equal", "station_equal"):
        raise ValueError("分配方式非法")
    names = station_names(
        read_json(inputs.preprocessing_run / "spatial/xiaobai-stops.geojson")
    )

    def csv(path):
        return pd.read_csv(filesystem_path(path), encoding="utf-8-sig", float_precision="round_trip")

    coverage = (
        csv(inputs.scheduling_dir / "allocation/station_service_coverage.csv")
        if inputs.allocation_method == "od_direct_equal"
        else None
    )
    demand = build_deterministic_dataset(
        normalize_deterministic(
            csv(inputs.demand_dir / "station_demand_base.csv"), names
        ),
        names,
        coverage,
    )
    schedule = build_dataset(
        csv(inputs.scheduling_dir / "v6/time_window_schedule_v6.csv"),
        csv(inputs.scheduling_dir / "v6/short_gap_transition_v6.csv"),
        coverage,
    )
    for name in (*SPATIAL_FILES, "xiaobai-routes.geojson"):
        source = (
            inputs.scheduling_dir / "routes/route_segments.geojson"
            if name == "xiaobai-routes.geojson"
            else inputs.preprocessing_run / "spatial" / name
        )
        with atomic_path(output / name) as temporary:
            shutil.copyfile(filesystem_path(source), filesystem_path(temporary))
    write_json(output / "station-demand.json", demand, allow_nan=False)
    write_json(output / "v6-scheduling.json", schedule, allow_nan=False)
    manifest = {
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
                "sha256": sha256_file(output / name),
                "size": filesystem_path(output / name).stat().st_size,
            }
            for name in VIEW_FILES
        ],
    }
    write_json(output / "snapshot.json", manifest, allow_nan=False)
    artifacts = VisualizationArtifacts(output)
    validate_written_visualization(inputs, artifacts)
    return artifacts


def validate_written_visualization(inputs, artifacts):
    from .validate_snapshot import validate_snapshot

    meta = read_json(artifacts.directory / "snapshot.json")
    if (
        meta["scenario_id"] != inputs.scenario_id
        or meta["allocation_method"] != inputs.allocation_method
        or meta["source_run_id"] != inputs.source_run_id
    ):
        raise ValueError("快照来源与应用参数不符")
    for name in (*SPATIAL_FILES, "xiaobai-routes.geojson"):
        source = (
            inputs.scheduling_dir / "routes/route_segments.geojson"
            if name == "xiaobai-routes.geojson"
            else inputs.preprocessing_run / "spatial" / name
        )
        if sha256_file(source) != sha256_file(artifacts.directory / name):
            raise ValueError("空间快照与来源不同")
    return validate_snapshot(artifacts.directory)
