"""Run the saved N01 workflow using a local workbook configuration."""
import argparse
import json
import sys
from pathlib import Path

import cgraph
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from nodes.campus_traffic import catalog

GRAPH = ROOT / "tests/workflows/campus_traffic_n01.json"
NODE = "campus_traffic.vehicle_allocation"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    args = parser.parse_args()
    config = args.config.resolve()
    values = json.loads(config.read_text(encoding="utf-8-sig"))["inputs"]
    inputs = {port.name: str(config.parent / values[port.name]) if values.get(port.name) else None
              for port in catalog.get_type(NODE).workbook_inputs}
    graph = cgraph.load_graph(json.loads(GRAPH.read_text(encoding="utf-8")))
    print(json.dumps(graph.lambdify()(**inputs), ensure_ascii=False))


if __name__ == "__main__":
    main()
