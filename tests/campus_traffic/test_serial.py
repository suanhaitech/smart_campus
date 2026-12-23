import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from campus_traffic.workflows.serial_workspace import BASE, DEMAND, publish, verify, workspace

if __package__:
    from .run_workflow import GRAPH, ROOT, create_task
else:
    from run_workflow import GRAPH, ROOT, create_task


class LocalTaskTest(unittest.TestCase):
    def test_entry_point_from_outside_repository(self):
        script = ROOT / "tests/campus_traffic/run_workflow.py"
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                [sys.executable, "-I", str(script), "--help"], cwd=folder,
                capture_output=True, check=True,
            )
            self.assertIn(b"--config", result.stdout)
            self.assertIn(b"--storage", result.stdout)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_default_uses_configured_output_root(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder).resolve() / "自定义输出"
            first = create_task(None, output, "first")
            second = create_task(None, output, "second")
            self.assertEqual(first, output / "serial/first")
            self.assertEqual(second, output / "serial/second")
            self.assertTrue(first.is_dir() and second.is_dir())

    def test_explicit_storage_is_exclusive(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder).resolve() / "default"
            target = output.parent / "explicit"
            self.assertEqual(create_task(target, output, "first"), target)
            marker = target / "description.json"
            marker.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                create_task(target, output, "second")
            self.assertEqual(marker.read_bytes(), b"existing")
            self.assertFalse(output.exists())


class HandoffTest(unittest.TestCase):
    def setUp(self):
        task = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, CAMPUS_TASK_ROOT=str(task), CAMPUS_RUN_ID="a"*32))
        self.root = workspace()
        self.root.mkdir(parents=True)
        self.data = self.root / "data"
        self.data.write_bytes(b"original")
        self.port = publish(self.root, BASE, [self.data])

    def test_chain(self):
        port = publish(self.root, DEMAND, [self.data])
        verify(self.root, DEMAND, port)
        self.data.write_bytes(b"modified")
        with self.assertRaises(ValueError):
            verify(self.root, DEMAND, port)
        self.data.unlink()
        with self.assertRaises(FileNotFoundError):
            verify(self.root, BASE, self.port)

    def test_isolation(self):
        with patch.dict(os.environ, CAMPUS_RUN_ID="b"*32):
            other = workspace()
            other.mkdir()
            file = other / "data"
            file.write_bytes(b"other")
            publish(other, BASE, [file])
            with self.assertRaises(ValueError):
                verify(other, BASE, self.port)
        p = Path(self.port)
        doc = json.loads(p.read_text("utf8"))
        doc["artifacts"][0]["path"] = "../" + self.root.name + "/data"
        p.write_text(json.dumps(doc), "utf8")
        with self.assertRaises(ValueError):
            verify(self.root, BASE, self.port)


class SerialGraphTest(unittest.TestCase):
    def test_platform_worker_reports_original_error(self):
        from nodes.campus_traffic import catalog
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ):
            os.environ.pop("CAMPUS_TASK_ROOT", None)
            os.environ.pop("CAMPUS_RUN_ID", None)
            with self.assertRaisesRegex(RuntimeError, "应用配置错误"):
                catalog.get_type("campus_traffic.preprocessing").run(storage=directory)
            self.assertNotIn("CAMPUS_TASK_ROOT", os.environ)
            self.assertNotIn("CAMPUS_RUN_ID", os.environ)
            self.assertFalse((Path(directory) / "description.json").exists())

    def test_platform_context_is_scoped_and_consumed(self):
        from contextvars import Context
        from nodes.campus_traffic import catalog

        def invoke(command, *, env, **kwargs):
            calls.append((env["CAMPUS_TASK_ROOT"], env["CAMPUS_RUN_ID"]))
            self.assertEqual(env["CAMPUS_WORKER_CLEANUP"], "1")
            Path(command[5]).write_text("{}", encoding="utf8")

        calls = []
        first, second = Context(), Context()
        start = catalog.get_type("campus_traffic.preprocessing").run
        predict = catalog.get_type("campus_traffic.demand_prediction").run
        allocate = catalog.get_type("campus_traffic.fleet_allocation").run
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ), patch(
                "subprocess.run", side_effect=invoke):
            os.environ.pop("CAMPUS_TASK_ROOT", None)
            os.environ.pop("CAMPUS_RUN_ID", None)
            task = Path(directory).resolve()
            (task / "second").mkdir()
            first.run(start, storage=str(task))
            second.run(start, storage=str(task / "second"))
            first.run(predict, preprocessing_manifest="first")
            second.run(predict, preprocessing_manifest="second")
            second.run(allocate, demand_manifest="second")
            first.run(allocate, demand_manifest="first")
            self.assertEqual(calls[0][0], str(task))
            self.assertEqual(calls[1][0], str(task / "second"))
            self.assertNotEqual(calls[0][1], calls[1][1])
            self.assertEqual(calls[2:], [calls[0], calls[1], calls[1], calls[0]])
            with self.assertRaisesRegex(RuntimeError, "上游节点"):
                first.run(allocate, demand_manifest="first")

    def test_one_source_and_manifest_per_node(self):
        import inspect
        from nodes.campus_traffic import catalog

        folder = ROOT / "nodes/campus_traffic"
        nodes = catalog.list_types()
        sources = [Path(inspect.getfile(node)).resolve() for node in nodes]
        self.assertEqual(len(sources), len(set(sources)))
        self.assertEqual(set(sources), set(folder.glob("*.py")) - {folder / "__init__.py"})
        self.assertEqual({p.with_suffix(".json") for p in sources}, set(folder.glob("*.json")))
        for node, source in zip(nodes, sources, strict=True):
            self.assertEqual(node.id, f"campus_traffic.{source.stem}")
            manifest = json.loads(source.with_suffix(".json").read_text("utf8"))
            self.assertEqual(manifest["id"], node.id)

    def test_standalone_adapters(self):
        """Each node file loads without the catalog package or a sibling module."""
        from runpy import run_path

        for stage, class_name in (("preprocessing", "Preprocessing"),
                                  ("demand_prediction", "DemandPrediction"),
                                  ("fleet_allocation", "FleetAllocation")):
            with self.subTest(stage=stage):
                path = ROOT / "nodes/campus_traffic" / f"{stage}.py"
                node = run_path(str(path))[class_name]
                inputs = {port.name: Path("工作目录") / port.name for port in node.inputs}
                outputs = {port.name: port.name for port in node.outputs}

                def check_worker(command, *, cwd, check, env, **kwargs):
                    self.assertEqual(command[1:4], ["-m", "campus_traffic.workflows.serial_stages", stage])
                    self.assertEqual(cwd, ROOT / "src")
                    self.assertEqual(env["PYTHONPATH"], str(cwd))
                    self.assertTrue(check)
                    request = json.loads(Path(command[4]).read_text("utf8"))
                    self.assertEqual(request, {k: str(v) for k, v in inputs.items()})
                    Path(command[5]).write_text(json.dumps(outputs), "utf8")

                with patch.dict(os.environ, CAMPUS_TASK_ROOT=str(ROOT), CAMPUS_RUN_ID="a"*32), \
                        patch("subprocess.run", side_effect=check_worker) as worker:
                    self.assertEqual(node.run(**inputs), outputs)
                    worker.assert_called_once()

    def test_node_protocol(self):
        from nodes.campus_traffic import catalog

        contracts = {
            "preprocessing": ("dataio.convert", "source"),
            "demand_prediction": ("result.metric", "compute"),
            "fleet_allocation": ("optimization.result", "solver"),
            "map_visualization": ("result.visualization", "sink"),
        }
        for name, (category, role) in contracts.items():
            with self.subTest(node=name):
                path = ROOT / "nodes/campus_traffic" / f"{name}.json"
                exported = json.loads(path.read_text("utf8"))
                node = catalog.get_type(f"campus_traffic.{name}")
                self.assertEqual(exported, json.loads(json.dumps(node.manifest_dict())))
                self.assertEqual(node.category, category)
                self.assertTrue(node.tags and node.description and node.display_name)
                self.assertEqual(node.extensions["semantic_role"], [role])
                self.assertEqual(node.extensions["physics_domains"], ["general"])
                for port in (*node.inputs, *node.outputs):
                    self.assertEqual(port.dtype, "file")
                    self.assertTrue(port.display_name and port.description and port.semantic_type)
                for port in node.inputs:
                    self.assertTrue(port.extensions["why_no_default"])

    def test_adjacent_edges_and_ports(self):
        import cgraph
        from nodes.campus_traffic import catalog
        graph = json.loads(GRAPH.read_text("utf8"))
        cgraph.load_graph(graph).lambdify()
        self.assertEqual([(edge["source"], edge["target"]) for edge in graph["edges"]],
                         [(1, 2), (2, 3), (3, 4)])
        previous = {}
        for i, node in enumerate(graph["nodes"], 1):
            definition = catalog.get_type(node["source"])
            self.assertEqual(node["uid"], i)
            self.assertEqual(set(node["kwargs"]), {port.name for port in definition.inputs})
            for port in definition.inputs:
                expression = node["kwargs"][port.name]
                self.assertEqual(expression["target"], i - 1)
                self.assertEqual(expression["index"]["value"], port.name)
                if i > 1:
                    self.assertEqual(previous[port.name].semantic_type, port.semantic_type)
            previous = {port.name: port for port in definition.outputs}
        self.assertEqual(graph["graph"]["exposes"]["target"], 4)
        self.assertEqual(graph["graph"]["exposes"]["index"]["value"], "description_file")

    def test_failed_run_and_retry(self):
        from campus_traffic.workflows.serial_stages import predict, preprocess
        task = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, CAMPUS_TASK_ROOT=str(task), CAMPUS_RUN_ID="c"*32))
        root = workspace()
        with self.assertRaises(ValueError):
            preprocess(root, task)
        with self.assertRaises(FileExistsError):
            preprocess(root, task)
        with self.assertRaises(FileNotFoundError):
            predict(root, root / BASE)
        self.assertFalse((root / BASE).exists())
        self.assertFalse((root / DEMAND).exists())
        self.assertFalse((task / "description.json").exists())
        with patch.dict(os.environ, CAMPUS_RUN_ID="d"*32):
            self.assertFalse(workspace().exists())

    @unittest.skipUnless(os.getenv("SERIAL_TASK"), "需要四节点任务及双节点基线")
    def test_fall_output(self):
        from campus_traffic.visualization.read_visualization_inputs import SNAPSHOT_FILES, read_json
        from campus_traffic.visualization.validate_snapshot import validate_snapshot
        task = Path(os.environ["SERIAL_TASK"])
        baseline = Path(os.environ["N01_TEST_BASELINE_DIR"]) / "visualization"
        self.assertEqual({p.name for p in task.iterdir()}, {*SNAPSHOT_FILES, "description.json"})
        self.assertEqual(read_json(task / "description.json"), {"type": "campus-map"})
        validate_snapshot(task)
        for name in ("station-demand.json", "v6-scheduling.json"):
            expected = read_json(baseline / name)["events"]
            actual = read_json(task / name)["events"]
            self.assertEqual(len(actual), 765)
            self.assertEqual(set(expected), set(actual))
            for key, event in actual.items():
                self.assertEqual(event, expected[key], f"{name} {key}")
        events = read_json(task / "v6-scheduling.json")["events"]
        self.assertEqual(sum(len(e["lines"]) for e in events.values()), 2295)
        self.assertEqual(sum(e["vehicle_hours"] for e in events.values()), 8061.5)
        self.assertEqual(sum(e["exact_vehicle_hours"] for e in events.values()), 7995.5)
        # The same transition is attached to both linked windows.
        linked = {key: e["short_gap_transition"] for key, e in events.items() if e.get("short_gap_transition")}
        days = {f"{week}|{day}" for week in range(2, 19) for day in range(1, 6)}
        self.assertEqual(set(linked), {f"{day}|{slot}" for day in days for slot in ("18:20", "19:00")})
        for day in days:
            transition = linked[f"{day}|19:00"]
            self.assertEqual(transition, linked[f"{day}|18:20"])
            self.assertTrue(transition["constraint_valid"])
            self.assertLessEqual(transition["reassigned_vehicles"], 2)
        for key, counts in {"2|1|07:30": [9, 11, 10], "2|1|09:40": [5, 15, 10],
                            "18|5|22:05": [4, 5, 4]}.items():
            self.assertEqual([line["vehicles"] for line in events[key]["lines"]], counts)
        stations = read_json(task / "station-demand.json")["events"]
        for field, total in (("direct_predicted", 892811), ("uncovered_predicted", 121073),
                             ("effective_predicted", 1013884)):
            self.assertEqual(sum(station[field] for rows in stations.values() for station in rows), total)
