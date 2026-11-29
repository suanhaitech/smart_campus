"""需求应用接口的命令行适配，所有输入均显式传入。"""
from campus_traffic.file_io import filesystem_path
import argparse
import json
import logging
import sys
from pathlib import Path
from .prepare_demand import DemandInputs, prepare_demand
from .prediction.demand_model_config import load_demand_model
from .scenarios.scenario_config import parse_scenario

def main(argv=None):
    parser=argparse.ArgumentParser(description='确定性需求计算')
    commands=parser.add_subparsers(dest='command',required=True)
    p = commands.add_parser("prepare")
    for option in ("preprocessing-run", "model-config", "scenario-config", "output-dir"):
        p.add_argument("--" + option, type=Path, required=True)
    args=parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s - %(message)s')
    try:
        model=load_demand_model(args.model_config)
        scene = parse_scenario(json.loads(filesystem_path(args.scenario_config).read_text(encoding="utf-8-sig")))
        prepare_demand(DemandInputs(args.preprocessing_run), scene, model, args.output_dir)
    except Exception as error:
        print(f'需求处理失败：{error}',file=sys.stderr)
        logging.exception('需求处理失败')
        return 1
    return 0

if __name__=='__main__':
    raise SystemExit(main())
