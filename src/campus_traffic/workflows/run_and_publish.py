"""Run one N01 application and publish its map when a destination is supplied."""
import argparse
import json
import sys
from pathlib import Path

from campus_traffic.visualization.publish_snapshot import publish_snapshot
from campus_traffic.workflows.run_lifecycle import run_application
from campus_traffic.workflows.visualization_run_config import load_application_config


def main(config_file, data_dir, result_file, *, include_convergence_plot=True):
    try:
        run = run_application(load_application_config(config_file),
                              include_convergence_plot=include_convergence_plot)
    except Exception as error:
        print(f"N01 计算失败：{error}", file=sys.stderr)
        return 1
    if data_dir is not None:
        try:
            publish_snapshot(run.run_dir, data_dir)
        except Exception as error:
            print(f"N01 发布失败，运行 {run.run_id} 已完成于 {run.run_dir}：{error}", file=sys.stderr)
            return 1
    result_file.write_text(json.dumps({"run_id": run.run_id, "run_dir": str(run.run_dir)}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("map_data")
    parser.add_argument("result", type=Path)
    parser.add_argument("--no-convergence-plot", action="store_true")
    args = parser.parse_args()
    raise SystemExit(main(args.config, Path(args.map_data) if args.map_data else None, args.result,
                          include_convergence_plot=not args.no_convergence_plot))
