"""生成指定调度时段和线路的校园配车地图。"""

import argparse
import sys
from math import cos, radians
from pathlib import Path

from campus_traffic.contracts import DAYS_OF_WEEK, DEMAND_EVENT_TIMES, WEEKS
from campus_traffic.file_io import atomic_path
from .build_schedule_views import LINE_IDS
from .read_visualization_inputs import event_key, read_json
from .validate_snapshot import validate_snapshot


def render_map_preview(snapshot_dir, destination, *, week=1, day_of_week=1, window_start="07:30", line="all"):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.collections import LineCollection
    from matplotlib.figure import Figure
    from matplotlib.font_manager import fontManager

    if week not in WEEKS:
        raise ValueError(f"教学周必须为 {WEEKS[0]}–{WEEKS[-1]}，收到 {week}")
    if day_of_week not in DAYS_OF_WEEK:
        raise ValueError(f"星期必须为 1（周一）至 5（周五），收到 {day_of_week}")
    if window_start not in DEMAND_EVENT_TIMES:
        raise ValueError(f"时段开始时间无效：{window_start}。可选：{'、'.join(DEMAND_EVENT_TIMES)}")
    if line != "all" and str(line) not in tuple(map(str, LINE_IDS)):
        raise ValueError(f"线路必须为 all、1、2 或 3，收到 {line}")
    snapshot_dir = Path(snapshot_dir)
    validate_snapshot(snapshot_dir)

    roads = read_json(snapshot_dir / "road-edges.geojson")["features"]
    routes = read_json(snapshot_dir / "xiaobai-routes.geojson")["features"]
    stops = read_json(snapshot_dir / "xiaobai-stops.geojson")["features"]
    schedule = read_json(snapshot_dir / "v6-scheduling.json")
    event = schedule["events"].get(event_key(week, day_of_week, window_start))
    if event is None:
        raise ValueError(f"快照缺少第 {week} 周、星期 {day_of_week}、{window_start} 的配车结果")

    all_lines = line == "all"
    shown_lines = [record for record in event["lines"] if all_lines or record["line_id"] == int(line)]
    shown_ids = {record["line_id"] for record in shown_lines}
    shown_routes = [route for route in routes if route["properties"]["line_id"] in shown_ids]
    served_stops = {route["properties"][key] for route in shown_routes
                    for key in ("from_station_id", "to_station_id")}
    shown_stops = [stop for stop in stops if all_lines or stop["properties"]["stop_id"] in served_stops]

    available = {font.name for font in fontManager.ttflist}
    family = next((name for name in ("Microsoft YaHei", "Noto Sans CJK SC", "SimHei", "WenQuanYi Zen Hei")
                   if name in available), None)
    road_label, stop_label = ("校园道路", "摆渡车站点") if family else ("Campus roads", "Shuttle stops")
    font = {"family": family or "DejaVu Sans"}

    figure = Figure(figsize=(10, 7), facecolor="white")
    FigureCanvasAgg(figure)
    axis = figure.add_axes((0.055, 0.135, 0.89, 0.70), facecolor="#f4f7f6")
    axis.add_collection(LineCollection(
        [road["geometry"]["coordinates"] for road in roads],
        colors="#becac8", linewidths=1.35, capstyle="round", label=road_label,
    ))
    colors = {1: "#2563b8", 2: "#a85b04", 3: "#7c3aad"}
    widths = {1: 6.0, 2: 4.0, 3: 2.0}
    for record in shown_lines:
        line_id, vehicles = record["line_id"], record["vehicles"]
        segments = [route["geometry"]["coordinates"] for route in shown_routes
                    if route["properties"]["line_id"] == line_id]
        axis.add_collection(LineCollection(
            segments, colors=colors[line_id], linewidths=widths[line_id] if all_lines else 4.0,
            capstyle="round",
            label=f"{line_id} 号线  |  {vehicles} 辆" if family else f"Route {line_id}  |  {vehicles} buses",
        ))
    longitudes, latitudes = zip(*(stop["geometry"]["coordinates"] for stop in shown_stops))
    axis.scatter(longitudes, latitudes, s=21, facecolors="white", edgecolors="#263938",
                 linewidths=0.85, zorder=3, label=stop_label)
    all_stop_points = [stop["geometry"]["coordinates"] for stop in stops]
    axis.update_datalim(all_stop_points)
    axis.update_datalim([point for route in routes for point in route["geometry"]["coordinates"]])
    mean_latitude = sum(point[1] for point in all_stop_points) / len(all_stop_points)
    axis.set_aspect(1 / cos(radians(mean_latitude)))
    axis.autoscale_view()
    axis.margins(0.06)
    axis.set_xticks([])
    axis.set_yticks([])
    for spine in axis.spines.values():
        spine.set_color("#e2e9e7")

    title = "校园摆渡车配车地图" if family else "Campus shuttle allocation"
    vehicle_count = sum(record["vehicles"] for record in shown_lines)
    period = f"{event['window_start']}–{event['window_end']}"
    if family:
        weekday = "一二三四五"[day_of_week - 1]
        subtitle = f"第 {week} 周 · 周{weekday} · {period}   |   投入 {vehicle_count} 辆"
    else:
        weekday = ("Mon", "Tue", "Wed", "Thu", "Fri")[day_of_week - 1]
        subtitle = f"Week {week} / {weekday} / {period}   |   {vehicle_count} buses in service"
    figure.text(0.055, 0.94, title, fontsize=24, fontfamily=font["family"], weight="bold", color="#142624")
    figure.text(0.055, 0.887, subtitle, fontsize=13, fontfamily=font["family"], color="#48605d")
    handles, labels = axis.get_legend_handles_labels()
    figure.legend(handles[1:-1], labels[1:-1], loc="lower center", bbox_to_anchor=(0.5, 0.064),
                  ncol=len(shown_lines), frameon=False, prop={**font, "size": 12})
    figure.legend([handles[0], handles[-1]], [labels[0], labels[-1]], loc="lower center",
                  bbox_to_anchor=(0.5, 0.018), ncol=2, frameon=False, prop={**font, "size": 10})
    with atomic_path(destination) as temporary:
        figure.savefig(temporary, format="png", dpi=155)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot_dir", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--week", type=int, default=1)
    parser.add_argument("--day-of-week", type=int, default=1)
    parser.add_argument("--window-start", default="07:30")
    parser.add_argument("--line", default="all")
    args = parser.parse_args()
    try:
        render_map_preview(args.snapshot_dir, args.destination, week=args.week, day_of_week=args.day_of_week,
                           window_start=args.window_start, line=args.line)
    except (KeyError, OSError, TypeError, ValueError) as error:
        print(f"N02 地图生成失败：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
