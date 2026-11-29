"""显式展示输入与轻量公共读写约定，不选择运行来源。"""

from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import json

SPATIAL_FILES = (
    "locations.geojson",
    "road-nodes.geojson",
    "road-edges.geojson",
    "xiaobai-stops.geojson",
)
VIEW_FILES = (
    *SPATIAL_FILES,
    "xiaobai-routes.geojson",
    "station-demand.json",
    "v6-scheduling.json",
)
SNAPSHOT_FILES = (*VIEW_FILES, "snapshot.json")


@dataclass(frozen=True)
class VisualizationInputs:
    preprocessing_run: Path
    demand_dir: Path
    scheduling_dir: Path
    scenario_id: str
    allocation_method: str = "od_direct_equal"
    source_run_id: str = ""

    @property
    def paths(self):
        return (
            *(self.preprocessing_run / "spatial" / name for name in SPATIAL_FILES),
            self.demand_dir / "station_demand_base.csv",
            self.scheduling_dir / "routes/route_segments.geojson",
            self.scheduling_dir / "v6/time_window_schedule_v6.csv",
            self.scheduling_dir / "v6/short_gap_transition_v6.csv",
            *(
                (self.scheduling_dir / "allocation/station_service_coverage.csv",)
                if self.allocation_method == "od_direct_equal"
                else ()
            ),
        )

    def snapshot(self, root=None):
        def value(path):
            path = Path(path).resolve()
            return (
                path.relative_to(root.resolve()).as_posix()
                if root and path.is_relative_to(root.resolve())
                else str(path)
            )

        return {
            **{
                name: value(getattr(self, name))
                for name in ("preprocessing_run", "demand_dir", "scheduling_dir")
            },
            "scenario_id": self.scenario_id,
            "allocation_method": self.allocation_method,
            "source_run_id": self.source_run_id,
        }

    @classmethod
    def from_dict(cls, document, root):
        data = dict(document)
        for name in ("preprocessing_run", "demand_dir", "scheduling_dir"):
            path = Path(data[name])
            data[name] = (
                (root / path).resolve() if not path.is_absolute() else path.resolve()
            )
        return cls(**data)


def event_key(week, day, time):
    return f"{week}|{day}|{time}"


def read_json(path):
    return json.loads(filesystem_path(Path(path)).read_text(encoding="utf-8-sig"))


from campus_traffic.file_io import sha256_file, filesystem_path

sha256 = sha256_file


def station_names(document):
    if document.get("type") != "FeatureCollection":
        raise ValueError("站点不是 GeoJSON FeatureCollection")
    result = {}
    for feature in document["features"]:
        props = feature["properties"]
        sid = props["stop_id"]
        if sid in result:
            raise ValueError("站点标识重复")
        if props.get("demand_enabled", True):
            result[sid] = props["stop_name"]
    if not result:
        raise ValueError("需求站点集合为空")
    return result
