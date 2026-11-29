"""两个预处理应用用例的显式命令行适配。"""
from __future__ import annotations
import argparse
import logging
import sys
from pathlib import Path
from .prepare_data import SpatialInputs, CourseInputs, SpatialArtifacts, prepare_spatial_data, prepare_course_data


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description='校园空间数据与课程人流预处理')
    commands = parser.add_subparsers(dest='mode', required=True)
    spatial = commands.add_parser('spatial')
    for flag in ['location-input', 'road-node-input', 'road-edge-input', 'station-input']:
        spatial.add_argument('--' + flag, type=Path, required=True)
    spatial.add_argument('--output-dir', type=Path, required=True)
    courses = commands.add_parser('courses')
    courses.add_argument('--course-schedule', type=Path, required=True)
    courses.add_argument('--student-data', type=Path, required=True)
    courses.add_argument('--student-sheet', default='sheet1')
    courses.add_argument('--spatial-dir', type=Path, required=True)
    courses.add_argument('--output-dir', type=Path, required=True)
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s - %(message)s')
    try:
        if args.mode == 'spatial':
            inputs = SpatialInputs(*(getattr(args, name).resolve() for name in ['location_input', 'road_node_input', 'road_edge_input', 'station_input']))
            prepare_spatial_data(inputs, args.output_dir.resolve())
        else:
            inputs = CourseInputs(args.course_schedule.resolve(), args.student_data.resolve(), args.student_sheet)
            prepare_course_data(inputs, SpatialArtifacts(args.spatial_dir.resolve()), args.output_dir.resolve())
    except (OSError, ValueError, TypeError, KeyError, ImportError) as error:
        print(f'预处理失败：{error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
