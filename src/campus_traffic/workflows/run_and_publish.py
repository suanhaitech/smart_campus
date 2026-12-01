"""Run one N01 application and publish its map when a destination is supplied."""
import json
import sys
from pathlib import Path

from campus_traffic.visualization.publish_snapshot import publish_snapshot
from campus_traffic.workflows.run_lifecycle import run_application
from campus_traffic.workflows.visualization_run_config import load_application_config


def main(config_file, data_dir, result_file, preview_dir=None):
    try:
        run = run_application(load_application_config(config_file))
    except Exception as error:
        print(f"N01 计算失败：{error}", file=sys.stderr)
        return 1
    if data_dir is not None:
        try:
            publish_snapshot(run.run_dir, data_dir)
        except Exception as error:
            print(f"N01 发布失败，运行 {run.run_id} 已完成于 {run.run_dir}：{error}", file=sys.stderr)
            return 1
    result = {"run_id": run.run_id, "run_dir": str(run.run_dir)}
    if preview_dir is not None:
        from campus_traffic.visualization.render_map_preview import render_map_preview

        preview = preview_dir / f"campus-map-{run.run_id}.png"
        try:
            render_map_preview(run.run_dir / "visualization", preview)
        except Exception as error:
            print(f"N01 地图预览生成失败，运行 {run.run_id} 已完成于 {run.run_dir}：{error}", file=sys.stderr)
            return 1
        result["map_image"] = preview.name
    result_file.write_text(json.dumps(result), encoding="utf-8")
    return 0


if __name__ == "__main__":
    config, data, result, *preview = sys.argv[1:]
    raise SystemExit(main(Path(config), Path(data) if data else None, Path(result),
                          Path(preview[0]) if preview else None))
