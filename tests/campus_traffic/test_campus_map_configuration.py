"""Check the TianGong application, executable graph and saved canvas together."""

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_ID = "2127935765332758528"
N01 = "campus_traffic.vehicle_allocation"
N02 = "campus_traffic.map_visualization"


def load(relative_path):
    return json.loads((ROOT / relative_path).read_text(encoding="utf-8"))


class CampusMapConfigurationTest(unittest.TestCase):
    def test_application_parameters_are_workbooks(self):
        app = load("apps/2130214389847035904/config.json")
        graph = load(f"workflows/{WORKFLOW_ID}/graph.json")
        allocation = next(node for node in graph["nodes"] if node["source"] == N01)
        workbooks = set(allocation["kwargs"]) - {"storage"}
        self.assertEqual(len(workbooks), 7)
        self.assertEqual(app["workflowIds"], [WORKFLOW_ID])
        self.assertEqual({p["name"] for p in app["params"]}, workbooks)
        self.assertEqual(len(app["params"]), len(workbooks))
        for param in app["params"]:
            self.assertEqual((param["workflowId"], param["nodeId"], param["dtype"]),
                             (WORKFLOW_ID, allocation["canvas_id"], "file"))
            self.assertEqual(param["value"], allocation["kwargs"][param["name"]]["value"])

    def test_published_graph_and_canvas_use_the_same_marker_port(self):
        graph = load(f"workflows/{WORKFLOW_ID}/graph.json")
        node = next(n for n in graph["nodes"] if n["source"] == N02)
        view = graph["view"]["forShowNodesConns"]
        canvas = next(n for n in view["nodes"] if n["id"] == node["canvas_id"])
        end = next(n for n in view["nodes"] if n["nodeType"] == "end")
        manifest = load("nodes/campus_traffic/map_visualization.json")
        self.assertEqual(set(node["kwargs"]), {"snapshot_manifest", "storage"})
        self.assertEqual(canvas["dslKwargs"], node["kwargs"])
        self.assertEqual(canvas["version"], manifest["version"])
        self.assertEqual(canvas["definition"]["meta"], manifest["meta"])
        self.assertEqual(canvas["nodeInfo"], node["nodeInfo"])
        self.assertEqual([p["name"] for p in canvas["nodeInfo"]["inputs"]],
                         ["snapshot_manifest", "storage"])
        output, = canvas["nodeInfo"]["outputs"]
        self.assertEqual((output["name"], output["dtype"]), ("description_file", "file"))
        output_ref = graph["graph"]["exposes"]["exprs"]["description_file"]
        self.assertEqual((output_ref["target"], output_ref["index"]["value"]),
                         (node["uid"], "description_file"))
        self.assertEqual(end["dslExposes"], graph["graph"]["exposes"])
        end_port, = end["nodeInfo"]["inputs"]
        self.assertEqual(end_port["dslExpr"], output_ref)
        self.assertEqual(end["portConnections"][end_port["name"]][0]["nodeId"], canvas["id"])
        self.assertEqual(canvas["outputPortConnections"]["description_file"][0]["nodeId"], end["id"])
        self.assertTrue(any(edge["from"] == {"nodeId": canvas["id"], "portName": "description_file"}
                            and edge["to"] == {"nodeId": end["id"], "portName": end_port["name"]}
                            for edge in view["connections"]))
