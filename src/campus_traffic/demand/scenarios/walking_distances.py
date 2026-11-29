from __future__ import annotations
import math
import heapq



EARTH_RADIUS_M = 6_371_008.8

def _xy(point: list[float], latitude: float) -> tuple[float, float]:
    scale = math.pi * EARTH_RADIUS_M / 180
    return point[0] * scale * math.cos(math.radians(latitude)), point[1] * scale

class WalkingNetwork:
    def __init__(self, nodes: dict, edges: dict, locations: dict):
        self.locations = locations
        self.graph: dict[str, list[tuple[str, float]]] = {}
        node_points = {f["properties"]["node_id"]: f["geometry"]["coordinates"] for f in nodes["features"]}
        if not node_points or not edges["features"]:
            raise ValueError("步行路网缺少节点或道路边")
        latitude = sum(p[1] for p in node_points.values()) / len(node_points)
        projections: dict[str, list[tuple[float, str, float]]] = {}
        segments: dict[str, tuple[str, str, float]] = {}
        for feature in edges["features"]:
            props = feature["properties"]
            edge_id, a, b = props["edge_id"], props["node_a_id"], props["node_b_id"]
            if a not in node_points or b not in node_points or edge_id in segments:
                raise ValueError(f"道路边引用错误或重复：{edge_id}")
            points = feature["geometry"]["coordinates"]
            if len(points) < 2:
                raise ValueError(f"道路边无有效折线：{edge_id}")
            xy = [_xy(p, latitude) for p in points]
            if math.dist(xy[0], _xy(node_points[a], latitude)) > 1 or math.dist(xy[-1], _xy(node_points[b], latitude)) > 1:
                raise ValueError(f"道路边端点与节点坐标不一致：{edge_id}")
            lengths = [math.dist(xy[i], xy[i + 1]) for i in range(len(xy) - 1)]
            total = sum(lengths)
            if total <= 0:
                raise ValueError(f"道路边长度为零：{edge_id}")
            segments[edge_id] = (a, b, total)
            projections[edge_id] = [(0.0, a, 0.0), (total, b, 0.0)]
        for location_id, feature in locations.items():
            point = feature["geometry"]["coordinates"]
            if len(point) != 2 or not all(math.isfinite(float(v)) for v in point):
                raise ValueError(f"地点坐标无效：{location_id}")
            p = _xy(point, latitude)
            best: tuple[float, str, float] | None = None
            for edge in edges["features"]:
                edge_id = edge["properties"]["edge_id"]
                xy = [_xy(q, latitude) for q in edge["geometry"]["coordinates"]]
                along = 0.0
                for q, r in zip(xy, xy[1:]):
                    length = math.dist(q, r)
                    fraction = max(0.0, min(1.0, ((p[0]-q[0])*(r[0]-q[0]) + (p[1]-q[1])*(r[1]-q[1])) / length**2))
                    foot = (q[0] + fraction*(r[0]-q[0]), q[1] + fraction*(r[1]-q[1]))
                    candidate = (math.dist(p, foot), edge_id, along + fraction*length)
                    if best is None or candidate < best:
                        best = candidate
                    along += length
            if best is None:
                raise ValueError(f"地点无法接入道路：{location_id}")
            connector, edge_id, along = best
            projections[edge_id].append((along, location_id, connector))
        for points in projections.values():
            points.sort(key=lambda x: (x[0], x[1]))
            for along, location_id, connector in points:
                if location_id in node_points:
                    continue
                projection_id = f"@{location_id}"
                self._link(location_id, projection_id, connector)
            projected = [(distance, name if name in node_points else f"@{name}") for distance, name, _ in points]
            for (left, a), (right, b) in zip(projected, projected[1:]):
                self._link(a, b, right-left)
        visited = set()
        stack = [next(iter(node_points))]
        while stack:
            current = stack.pop()
            if current in visited:
                continue
            visited.add(current)
            stack.extend(next_node for next_node, _ in self.graph.get(current, ()) if next_node not in visited)
        if set(node_points) - visited or set(locations) - visited:
            raise ValueError("步行路网不连通或地点无法接入")
        self._cache: dict[str, dict[str, float]] = {}

    def _link(self, a: str, b: str, length: float) -> None:
        self.graph.setdefault(a, []).append((b, length))
        self.graph.setdefault(b, []).append((a, length))

    def distance(self, origin: str, destination: str) -> float:
        if origin not in self.locations or destination not in self.locations:
            raise ValueError(f"地点不在路网目录：{origin}→{destination}")
        if origin not in self._cache:
            distances = {origin: 0.0}
            queue = [(0.0, origin)]
            while queue:
                distance, current = heapq.heappop(queue)
                if distance > distances[current]:
                    continue
                for adjacent, length in self.graph[current]:
                    candidate = distance + length
                    if candidate < distances.get(adjacent, math.inf):
                        distances[adjacent] = candidate
                        heapq.heappush(queue, (candidate, adjacent))
            self._cache[origin] = distances
        result = self._cache[origin].get(destination, math.inf)
        if not math.isfinite(result):
            raise ValueError(f"地点之间道路不连通：{origin}→{destination}")
        return result
