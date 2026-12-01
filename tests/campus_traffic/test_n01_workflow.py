"""在仓库根目录执行 unittest discover -s tests/campus_traffic。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import cgraph
import pandas as pd

from nodes.campus_traffic import catalog

ROOT = Path(__file__).resolve().parents[2]
GRAPH = ROOT / "workflows/campus_traffic_n01.json"
NODE = "campus_traffic.vehicle_allocation"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def execute(inputs):
    return cgraph.load_graph(read_json(GRAPH)).lambdify()(**inputs)


class N01WorkflowTest(unittest.TestCase):
    def test_export(self):
        node = read_json(ROOT / "nodes/campus_traffic/vehicle_allocation.json")
        self.assertIsInstance(node, dict)
        self.assertEqual(node, json.loads(json.dumps(catalog.get_type(NODE).manifest_dict())))
        self.assertEqual(node["id"], NODE)
        self.assertEqual(read_json(GRAPH)["nodes"][0]["source"], NODE)
        self.assertEqual(node["meta"]["source"], NODE)
        self.assertEqual(node["extensions"]["semantic_role"], ["solver"])
        self.assertEqual(node["extensions"]["physics_domains"], ["general"])
        self.assertTrue(node["meta"]["tags"])
        self.assertEqual(len(node["meta"]["inputs"]), 7)
        for port in node["meta"]["inputs"]:
            self.assertEqual(port["dtype"], "file")
            self.assertEqual(port["semantic_type"], port["name"])
            self.assertTrue(port["description"])
            self.assertTrue(port["extensions"]["why_no_default"])
        result, = node["meta"]["outputs"]
        self.assertEqual(result["dtype"], "dict")
        self.assertEqual(result["semantic_type"], "time_window_vehicle_allocation_result")
        for field in ("run_id", "map_url"):
            self.assertIn(field, result["description"])

    def test_required_inputs(self):
        ports = catalog.get_type(NODE).inputs
        with tempfile.TemporaryDirectory() as folder:
            workbook = Path(folder) / "input.xlsx"
            pd.DataFrame().to_excel(workbook, index=False)
            inputs = {port.name: str(workbook) for port in ports}
            for port in ports:
                with self.subTest(port=port.name):
                    with self.assertRaisesRegex(RuntimeError, f"缺少必填文件：{port.display_name}"):
                        execute({**inputs, port.name: None})

    @unittest.skipUnless(os.getenv("N01_TEST_CONFIG"), "真实算例需要 N01_TEST_CONFIG")
    def test_configured_output_baseline(self):
        config = Path(os.environ["N01_TEST_CONFIG"]).resolve()
        inputs = {key: str(config.parent / value) for key, value in read_json(config)["inputs"].items()}
        # The workflow host may expose a different package with the same name.
        # Keep the temporary base short enough for Windows to clean up nested artifacts.
        folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="n01-test-", dir=ROOT)))
        foreign_package = folder / "campus_traffic"
        foreign_package.mkdir()
        (foreign_package / "__init__.py").write_text(
            'raise RuntimeError("Foreign campus_traffic was imported")', encoding="utf-8"
        )
        output_root, map_data = folder / "runs", folder / "map-data"
        with patch.dict(os.environ, {
            "PYTHONPATH": str(folder),
            "CAMPUS_TRAFFIC_OUTPUT_ROOT": str(output_root),
            "CAMPUS_TRAFFIC_MAP_DATA_DIR": str(map_data),
        }):
            result = execute(inputs)
        self.assertEqual(set(result), {"run_id", "map_url"})
        run_id = result["run_id"]
        self.assertEqual(parse_qs(urlsplit(result["map_url"]).query), {"run": [run_id]})
        data = map_data / "snapshots" / run_id
        self.assertEqual(read_json(data / "map-data-manifest.json")["source_run_id"], run_id)
        completed = output_root / "application/completed"
        self.assertEqual(read_json(completed / run_id / "manifest.json")["run_id"], run_id)
        schedule = Path("scheduling/v6/time_window_schedule_v6.csv")
        keys = ["week", "day_of_week", "window_start", "window_end"]
        columns = [f"v6_ga_line_{i}_vehicles" for i in (1, 2, 3)]
        columns += ["v6_ga_active_vehicles", "v6_ga_idle_vehicles"]
        baseline = ROOT / "runs/application/completed/20261119T032333Z-6ef2be0b-9f6f7d96"
        baseline_dir = Path(os.environ.get("N01_TEST_BASELINE_DIR", baseline))

        def allocations(identifier):
            table = pd.read_csv(completed / identifier / schedule)
            return table.set_index(keys, verify_integrity=True)[columns].sort_index()

        actual = allocations(run_id)
        self.assertEqual(len(actual), 720)
        baseline_table = pd.read_csv(baseline_dir / schedule)
        expected = baseline_table.set_index(keys, verify_integrity=True)[columns].sort_index()
        pd.testing.assert_frame_equal(actual, expected, check_exact=True)
        print(result["map_url"])
