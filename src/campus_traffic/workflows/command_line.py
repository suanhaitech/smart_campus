"""运行校园交通应用。"""
import argparse
import sys
from .visualization_run_config import load_application_config
from .config_document import ConfigError
from .run_lifecycle import PipelineRunError, run_application


def main(argv=None):
    parser = argparse.ArgumentParser(description="校园交通应用")
    app = parser.add_subparsers(required=True).add_parser("application")
    app.add_argument("--config", required=True)
    args = parser.parse_args(argv)
    try:
        result = run_application(load_application_config(args.config))
    except ConfigError as error:
        print(f"配置错误：{error}", file=sys.stderr)
        return 2
    except (PipelineRunError, OSError, RuntimeError) as error:
        print(f"运行失败：{error}", file=sys.stderr)
        if isinstance(error, PipelineRunError) and error.run_dir:
            print(f"诊断目录：{error.run_dir}", file=sys.stderr)
        return 1
    print(f"运行完成：{result.run_id}")
    print(f"地图快照：{result.run_dir / 'visualization' / 'snapshot.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
