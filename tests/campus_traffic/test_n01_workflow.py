"""在仓库根目录执行 unittest discover -s tests/campus_traffic。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cgraph
import pandas as pd

from nodes.campus_traffic import catalog

ROOT = Path(__file__).resolve().parents[2]
GRAPH = ROOT / "workflows/campus_traffic_n01.json"
NODE = "campus_traffic.vehicle_allocation"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def execute(inputs):
    document = read_json(GRAPH)
    if "storage" in inputs:
        document["nodes"][0]["kwargs"]["storage"] = {
            "__type__": "VariableGetItemExpr", "target": 0,
            "index": {"__type__": "ConstExpr", "value": "storage"},
        }
    return cgraph.load_graph(document).lambdify()(**inputs)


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
        *workbooks, storage = node["meta"]["inputs"]
        self.assertEqual(len(workbooks), 7)
        self.assertEqual(storage["name"], "storage")
        self.assertEqual(storage["dtype"], "file")
        self.assertIsNone(storage["default"])
        for port in workbooks:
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
        ports = catalog.get_type(NODE).workbook_inputs
        with tempfile.TemporaryDirectory() as folder:
            workbook = Path(folder) / "input.xlsx"
            pd.DataFrame().to_excel(workbook, index=False)
            inputs = {port.name: str(workbook) for port in ports}
            for port in ports:
                with self.subTest(port=port.name):
                    with self.assertRaisesRegex(RuntimeError, f"缺少必填文件：{port.display_name}"):
                        execute({**inputs, port.name: None})
            with self.assertRaisesRegex(RuntimeError, "任务结果目录无效"):
                execute({**inputs, "storage": str(workbook)})

    @unittest.skipUnless(os.getenv("N01_TEST_CONFIG"), "真实算例需要 N01_TEST_CONFIG")
    def test_platform_storage_baseline(self):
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
        with patch.dict(os.environ, {
            "PYTHONPATH": str(folder),
            "CAMPUS_TRAFFIC_OUTPUT_ROOT": "",
            "CAMPUS_TRAFFIC_MAP_DATA_DIR": "",
        }):
            result = execute({**inputs, "storage": str(folder)})
        self.assertEqual(set(result), {"run_id", "map_url", "map_image", "schedule_csv", "snapshot_dir"})
        run_id = result["run_id"]
        self.assertIsNone(result["map_url"])
        self.assertEqual(result["map_image"], f"campus-map-{run_id}.png")
        with (folder / result["map_image"]).open("rb") as preview:
            self.assertEqual(preview.read(8), b"\x89PNG\r\n\x1a\n")
        completed = folder / "campus_traffic/runs/application/completed" / run_id
        self.assertEqual(read_json(completed / "manifest.json")["run_id"], run_id)
        self.assertEqual(folder / result["snapshot_dir"], completed / "visualization")
        self.assertTrue((folder / result["snapshot_dir"] / "snapshot.json").is_file())
        schedule = Path("scheduling/v6/time_window_schedule_v6.csv")
        self.assertEqual(folder / result["schedule_csv"], completed / schedule)
        keys = ["week", "day_of_week", "window_start", "window_end"]
        columns = [f"v6_ga_line_{i}_vehicles" for i in (1, 2, 3)]
        columns += ["v6_ga_active_vehicles", "v6_ga_idle_vehicles"]
        baseline = ROOT / "runs/application/completed/20261119T032333Z-6ef2be0b-9f6f7d96"
        baseline_dir = Path(os.environ.get("N01_TEST_BASELINE_DIR", baseline))

        actual_table = pd.read_csv(folder / result["schedule_csv"])
        actual = actual_table.set_index(keys, verify_integrity=True)[columns].sort_index()
        self.assertEqual(len(actual), 720)
        baseline_table = pd.read_csv(baseline_dir / schedule)
        expected = baseline_table.set_index(keys, verify_integrity=True)[columns].sort_index()
        pd.testing.assert_frame_equal(actual, expected, check_exact=True)
