"""Render the default scheduling window for the platform's image viewer."""

from math import cos, radians

from campus_traffic.file_io import atomic_path
from .read_visualization_inputs import read_json


def render_map_preview(snapshot_dir, destination):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.collections import LineCollection
    from matplotlib.figure import Figure

    roads = read_json(snapshot_dir / "road-edges.geojson")["features"]
    routes = read_json(snapshot_dir / "xiaobai-routes.geojson")["features"]
    stops = read_json(snapshot_dir / "xiaobai-stops.geojson")["features"]
    schedule = read_json(snapshot_dir / "v6-scheduling.json")
    default = schedule["metadata"]["default_event"]
    event = schedule["events"][f"{default['week']}|{default['day_of_week']}|{default['window_start']}"]

    figure = Figure(figsize=(10, 7), facecolor="white")
    FigureCanvasAgg(figure)
    axis = figure.add_axes((0.055, 0.135, 0.89, 0.70), facecolor="#f4f7f6")
    axis.add_collection(LineCollection(
        [road["geometry"]["coordinates"] for road in roads],
        colors="#becac8", linewidths=1.35, capstyle="round", label="Campus roads",
    ))
    colors = {1: "#2563b8", 2: "#a85b04", 3: "#7c3aad"}
    for line, width in zip(event["lines"], (6.0, 4.0, 2.0), strict=True):
        line_id = line["line_id"]
        segments = [route["geometry"]["coordinates"] for route in routes
                    if route["properties"]["line_id"] == line_id]
        axis.add_collection(LineCollection(
            segments, colors=colors[line_id], linewidths=width, capstyle="round",
            label=f"Route {line_id}  |  {line['vehicles']} buses",
        ))
    longitudes, latitudes = zip(*(stop["geometry"]["coordinates"] for stop in stops))
    axis.scatter(longitudes, latitudes, s=21, facecolors="white", edgecolors="#263938",
                 linewidths=0.85, zorder=3, label="Shuttle stops")
    axis.set_aspect(1 / cos(radians(sum(latitudes) / len(latitudes))))
    axis.autoscale_view()
    axis.margins(0.06)
    axis.set_xticks([])
    axis.set_yticks([])
    for spine in axis.spines.values():
        spine.set_color("#e2e9e7")

    figure.text(0.055, 0.94, "Campus shuttle allocation", fontsize=24, weight="bold", color="#142624")
    weekday = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[event["day_of_week"] - 1]
    period = f"Week {event['week']} / {weekday} / {event['window_start']} - {event['window_end']}"
    figure.text(0.055, 0.887, f"{period}   |   {event['active_vehicles']} buses in service",
                fontsize=13, color="#48605d")
    handles, labels = axis.get_legend_handles_labels()
    figure.legend(handles[1:4], labels[1:4], loc="lower center", bbox_to_anchor=(0.5, 0.064),
                  ncol=3, frameon=False, fontsize=12)
    figure.legend([handles[0], handles[-1]], [labels[0], labels[-1]], loc="lower center",
                  bbox_to_anchor=(0.5, 0.018), ncol=2, frameon=False, fontsize=10)
    with atomic_path(destination) as temporary:
        figure.savefig(temporary, format="png", dpi=155)
