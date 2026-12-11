"""展示生成、发布与活动快照校验的薄命令入口。"""

import argparse
import sys
from pathlib import Path
from .read_visualization_inputs import VisualizationInputs, read_json


def main(argv=None):
    parser = argparse.ArgumentParser(description="校园地图展示与快照发布")
    commands = parser.add_subparsers(dest="mode", required=True)
    p = commands.add_parser("prepare")
    p.add_argument("--parameters", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    p = commands.add_parser("publish")
    p.add_argument("--run-dir", type=Path, required=True)
    p.add_argument("--data-dir", type=Path, required=True)
    p = commands.add_parser("check-active")
    p.add_argument("--data-dir", type=Path, required=True)
    p = commands.add_parser("register-task-map", help="校验任务根目录快照并写入交互地图标识")
    p.add_argument("--task-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.mode == "prepare":
            from .prepare_visualization import prepare_visualization

            document = read_json(args.parameters)
            prepare_visualization(
                VisualizationInputs.from_dict(document, args.parameters.parent.parent),
                args.output_dir,
            )
        elif args.mode == "publish":
            from .publish_snapshot import publish_snapshot

            print(publish_snapshot(args.run_dir, args.data_dir))
        elif args.mode == "register-task-map":
            from campus_traffic.file_io import write_json
            from .validate_snapshot import validate_snapshot

            validate_snapshot(args.task_dir)
            write_json(args.task_dir / "description.json", {"type": "campus-map"})
        else:
            from .publish_snapshot import check_active_snapshot

            print(check_active_snapshot(args.data_dir))
    except (ValueError, KeyError, TypeError, FileNotFoundError) as error:
        print(f"可视化输入错误：{error}", file=sys.stderr)
        return 2
    except (OSError, RuntimeError) as error:
        print(f"可视化执行失败：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
