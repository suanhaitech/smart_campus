"""调度应用接口的薄命令适配。"""
from campus_traffic.file_io import filesystem_path

from pathlib import Path
import argparse
import json
import sys
from .prepare_schedule import (
    SchedulingInputs,
    prepare_routes,
    prepare_allocation,
    solve_schedule,
)
from .scheduling_config import SchedulingConfig


def main(argv=None):
    parser = argparse.ArgumentParser(description="校园交通调度")
    commands = parser.add_subparsers(dest="mode", required=True)
    for mode in ("routes", "allocate", "solve"):
        command = commands.add_parser(mode)
        command.add_argument("--parameters", type=Path, required=True)
        command.add_argument("--output-dir", type=Path, required=True)
        if mode in ("allocate", "solve"):
            command.add_argument("--routes-dir", type=Path, required=True)
        if mode == "solve":
            command.add_argument("--allocation-dir", type=Path, required=True)
            command.add_argument("--no-convergence-plot", action="store_true")
    args = parser.parse_args(argv)
    try:
        document = json.loads(filesystem_path(args.parameters).read_text(encoding="utf-8-sig"))
        config = SchedulingConfig.from_dict(document["scheduling"])
        def resolve(value):
            path=Path(value)
            return path if path.is_absolute() else (args.parameters.parent.parent/path).resolve()
        inputs = SchedulingInputs(
            resolve(document["demand_run"]),
            resolve(document["preprocessing_run"]),
            document["scenario_id"],
            resolve(document["route_table"]),
        )
        from .read_scheduling_inputs import check_output_directory

        check_output_directory(
            args.output_dir,
            (
                inputs.demand_run,
                inputs.preprocessing_run,
                inputs.route_table,
                args.parameters,
            ),
        )
        if args.mode == "routes":
            prepare_routes(inputs, config, args.output_dir)
        elif args.mode == "allocate":
            prepare_allocation(inputs, config, args.routes_dir, args.output_dir)
        elif args.mode == "solve":
            solve_schedule(
                config, args.routes_dir, args.allocation_dir, args.output_dir,
                include_convergence_plot=not args.no_convergence_plot,
            )
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"调度输入错误：{error}", file=sys.stderr)
        return 2
    except RuntimeError as error:
        print(f"调度执行失败：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
