"""写入预处理产物，运行生命周期由编排模块管理。"""
from __future__ import annotations
import json
from pathlib import Path
import pandas as pd
SPATIAL_FILES = ('locations.geojson', 'road-nodes.geojson', 'road-edges.geojson', 'xiaobai-stops.geojson', 'station_road_positions.csv')
COURSE_FILES = ('intermediate/course_schedule_cleaned.csv', 'intermediate/class_dorm_distribution.csv', 'intermediate/location_mapping.csv', 'intermediate/class_schedule_timeline.csv', 'final/building_release_events.csv', 'final/post_class_flows.csv', 'final/building_entry_events.csv', 'final/pre_class_flows.csv', 'reports/course_schedule_exclusions.csv', 'reports/class_schedule_timeline_exclusions.csv', 'reports/validation_report.csv')

def write_frame(frame: pd.DataFrame, path: Path) -> None:
    from campus_traffic.file_io import atomic_path
    with atomic_path(path) as temporary:
        frame.to_csv(temporary, index=False, encoding='utf-8-sig')

def write_geojson(document: dict, path: Path) -> None:
    filesystem_path(path.parent).mkdir(parents=True, exist_ok=True)
    filesystem_path(path).write_text(json.dumps(document, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

from campus_traffic.file_io import append_validation_report as append_validation_report, filesystem_path

__all__ = ["SPATIAL_FILES", "COURSE_FILES", "write_frame", "write_geojson", "append_validation_report"]
