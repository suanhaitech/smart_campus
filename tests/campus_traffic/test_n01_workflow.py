"""在仓库根目录执行 unittest discover -s tests/campus_traffic。"""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cgraph
import numpy as np
import pandas as pd
from matplotlib.image import imread

from nodes.campus_traffic import catalog

ROOT = Path(__file__).resolve().parents[2]
GRAPH = ROOT / "tests/workflows/campus_traffic_n01.json"
MAP_GRAPH = ROOT / "tests/workflows/campus_traffic_map.json"
NODE = "campus_traffic.vehicle_allocation"
MAP_NODE = "campus_traffic.map_visualization"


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
        self.assertEqual(node["version"], "2.0.0")
        self.assertEqual(node["meta"]["category"], "optimization.result")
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
        result, snapshot = node["meta"]["outputs"]
        self.assertEqual(result["dtype"], "dict")
        self.assertEqual(result["semantic_type"], "time_window_vehicle_allocation_result")
        for field in ("run_id", "map_url"):
            self.assertIn(field, result["description"])
        map_node = read_json(ROOT / "nodes/campus_traffic/map_visualization.json")
        self.assertEqual(map_node, json.loads(json.dumps(catalog.get_type(MAP_NODE).manifest_dict())))
        self.assertEqual(map_node["version"], "1.0.0")
        self.assertEqual(map_node["meta"]["category"], "result.visualization")
        self.assertEqual(map_node["extensions"]["semantic_role"], ["sink"])
        self.assertEqual(map_node["extensions"]["physics_domains"], ["general"])
        self.assertEqual(storage["semantic_type"], map_node["meta"]["inputs"][1]["semantic_type"])
        for definition in (node, map_node):
            for tag in definition["meta"]["tags"]:
                self.assertRegex(tag, r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
            for port in definition["meta"]["inputs"] + definition["meta"]["outputs"]:
                self.assertTrue(port["semantic_type"], port["name"])
                self.assertTrue(port["description"], port["name"])
                if port["dtype"] == "menu":
                    self.assertIn(port["default"], port["items"])
        self.assertEqual(snapshot["name"], "snapshot_manifest")
        self.assertEqual(snapshot["dtype"], "file")
        self.assertEqual(snapshot["semantic_type"], map_node["meta"]["inputs"][0]["semantic_type"])
        image, = map_node["meta"]["outputs"]
        self.assertEqual((image["name"], image["dtype"]), ("map_image", "file"))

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

    def test_invalid_map_parameters(self):
        node = catalog.get_type(MAP_NODE)
        with tempfile.TemporaryDirectory() as folder:
            storage = Path(folder)
            snapshot = storage / "snapshot.json"
            snapshot.write_text("{}", encoding="utf-8")
            for parameter, value, error in (
                ("week", 19, "教学周必须"),
                ("day_of_week", 6, "星期必须"),
                ("window_start", "12:00", "时段开始时间无效"),
                ("line", "4", "线路必须"),
            ):
                with self.subTest(parameter=parameter):
                    with self.assertRaisesRegex(RuntimeError, error):
                        node.run(storage=storage, snapshot_manifest=snapshot, **{parameter: value})
            self.assertFalse((storage / "campus-map.png").exists())
            self.assertFalse((storage / "description.json").exists())

    @unittest.skipUnless(os.getenv("N01_TEST_CONFIG"), "真实算例需要 N01_TEST_CONFIG")
    def test_platform_storage_baseline(self):
        config = Path(os.environ["N01_TEST_CONFIG"]).resolve()
        inputs = {key: str(config.parent / value) for key, value in read_json(config)["inputs"].items()}
        evidence_path = os.getenv("N01_TEST_ARTIFACT_DIR")
        evidence = Path(evidence_path).resolve() if evidence_path else None
        if evidence is None:
            # Keep the temporary base short enough for Windows to clean up nested artifacts.
            folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="n01-test-", dir=ROOT)))
        else:
            folder = evidence / "task"
            folder.mkdir(parents=True)
        # The workflow host may expose a different package with the same name.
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
            graph = cgraph.load_graph(read_json(MAP_GRAPH))
            result = graph.lambdify()(**inputs, storage=str(folder))
        image = folder / "campus-map.png"
        description = folder / "description.json"
        self.assertEqual(Path(result), image)
        self.assertEqual(list(folder.rglob("*.png")), [image])
        self.assertEqual(read_json(description), {"type": "campus-map"})
        completed, = (folder / "campus_traffic/runs/application/completed").iterdir()
        manifest = read_json(completed / "manifest.json")
        self.assertEqual(manifest["run_id"], completed.name)
        schedule_outputs = next(stage["outputs"] for stage in manifest["stages"] if stage["name"] == "v6_schedule")
        self.assertIn("scheduling/v6/convergence.csv", {record["path"] for record in schedule_outputs})
        self.assertTrue((completed / "scheduling/v6/convergence.csv").is_file())
        snapshot = completed / "visualization/snapshot.json"
        self.assertEqual(read_json(snapshot)["source_run_id"], completed.name)
        schedule = Path("scheduling/v6/time_window_schedule_v6.csv")
        keys = ["week", "day_of_week", "window_start", "window_end"]
        columns = [f"v6_ga_line_{i}_vehicles" for i in (1, 2, 3)]
        columns += ["v6_ga_active_vehicles", "v6_ga_idle_vehicles"]
        baseline = ROOT / "runs/application/completed/20261119T032333Z-6ef2be0b-9f6f7d96"
        baseline_dir = Path(os.environ.get("N01_TEST_BASELINE_DIR", baseline))

        actual_table = pd.read_csv(completed / schedule)
        actual = actual_table.set_index(keys, verify_integrity=True)[columns].sort_index()
        self.assertEqual(len(actual), 720)
        baseline_table = pd.read_csv(baseline_dir / schedule)
        expected = baseline_table.set_index(keys, verify_integrity=True)[columns].sort_index()
        pd.testing.assert_frame_equal(actual, expected, check_exact=True)

        events = read_json(snapshot.parent / "v6-scheduling.json")["events"]
        self.assertEqual([row["vehicles"] for row in events["1|1|07:30"]["lines"]], [8, 5, 5])
        self.assertEqual([row["vehicles"] for row in events["1|1|09:40"]["lines"]], [11, 7, 6])
        self.assertEqual(
            [port.items for port in catalog.get_type(MAP_NODE).inputs if port.name == "window_start"],
            [[row["start"] for row in read_json(snapshot.parent / "v6-scheduling.json")["metadata"]["windows"]]],
        )

        palette = read_json(ROOT / "src/campus_traffic/campus-map/src/map-palette.json")

        def palette_color(name):
            return tuple(bytes.fromhex(palette[name].removeprefix("#")))

        route_colors = [palette_color(f"route-line-{line}") for line in (1, 2, 3)]
        map_colors = [palette_color(name) for name in
                      ("map-background", "campus-ground", "road-border", "road-surface", "xiaobai-stop-border",
                       "endpoint-color", "teaching-color", "dormitory-color", "dining-color")]

        def has_colors(colors):
            rgb = np.rint(imread(image)[:, :, :3] * 255).astype(np.uint8)
            rgb = rgb[:, rgb.shape[1] // 3:]
            return [bool((rgb == color).all(axis=2).any()) for color in colors]

        default_image = image.read_bytes()
        self.assertTrue(default_image.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(all(has_colors(map_colors)))
        self.assertEqual(has_colors(route_colors), [True, True, True])
        if evidence is not None:
            (evidence / "default.png").write_bytes(default_image)
        node = catalog.get_type(MAP_NODE)
        self.assertEqual(Path(node.run(storage=folder, snapshot_manifest=snapshot,
                                       window_start="09:40")["map_image"]), image)
        self.assertNotEqual(image.read_bytes(), default_image)
        self.assertEqual(has_colors(route_colors), [True, True, True])
        if evidence is not None:
            shutil.copyfile(image, evidence / "alternate.png")
        node.run(storage=folder, snapshot_manifest=snapshot, window_start="09:40", line="2")
        self.assertTrue(all(has_colors(map_colors)))
        self.assertEqual(has_colors(route_colors), [False, True, False])
        self.assertEqual(list(folder.rglob("*.png")), [image])
        if evidence is not None:
            shutil.copyfile(image, evidence / "line-2.png")

        with tempfile.TemporaryDirectory(prefix="n02-corrupt-", dir=ROOT) as scratch:
            corrupt = Path(scratch) / "snapshot"
            shutil.copytree(snapshot.parent, corrupt)
            (corrupt / "xiaobai-routes.geojson").write_text("{}", encoding="utf-8")
            previous_image = image.read_bytes()
            previous_description = description.read_bytes()
            with self.assertRaisesRegex(RuntimeError, "快照文件缺失、越界或哈希不符"):
                node.run(storage=folder, snapshot_manifest=corrupt / "snapshot.json")
            self.assertEqual(image.read_bytes(), previous_image)
            self.assertEqual(description.read_bytes(), previous_description)
