"""生成指定调度时段和线路的校园配车地图。"""

import argparse
import sys
from math import cos, radians
from pathlib import Path

from campus_traffic.contracts import DAYS_OF_WEEK
from campus_traffic.file_io import atomic_path, write_json
from .build_schedule_views import LINE_IDS
from .map_landmarks import draw_map_landmarks
from .map_theme import PALETTE
from .read_visualization_inputs import event_key, read_json
from .validate_snapshot import validate_snapshot

ROUTE_COLORS = {line: PALETTE[f"route-line-{line}"] for line in LINE_IDS}
MUTED_TEXT = "#4b6863"
BUNDLED_FONT = Path(__file__).with_name("fonts") / "CampusMapSans.ttf"


def _map_font():
    from matplotlib.font_manager import FontProperties, fontManager
    from matplotlib.ft2font import FT2Font

    available = {font.name for font in fontManager.ttflist}
    family = next((name for name in ("Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC", "SimHei",
                                    "WenQuanYi Zen Hei") if name in available), None)
    if family is None and BUNDLED_FONT.is_file():
        fontManager.addfont(BUNDLED_FONT)
        family = FontProperties(fname=BUNDLED_FONT).get_name()
    font = FontProperties(family=[family or "DejaVu Sans"], weight="bold")
    glyphs = FT2Font(fontManager.findfont(font)).get_charmap()
    return family, glyphs


def _draw_schedule_summary(figure, event, shown_lines, family):
    from matplotlib.patches import FancyBboxPatch, Rectangle

    def card(x, y, width, height, *, fill=PALETTE["panel-background-solid"], border=PALETTE["panel-border"]):
        figure.add_artist(FancyBboxPatch(
            (x, y), width, height, boxstyle="round,pad=0,rounding_size=0.007",
            transform=figure.transFigure, facecolor=fill, edgecolor=border, linewidth=0.85,
        ))

    def label(x, y, value, size, *, color=PALETTE["text-color"], **kwargs):
        figure.text(x, y, value, va="center", color=color, fontsize=size,
                    fontfamily=family or "DejaVu Sans", **kwargs)

    card(0.035, 0.807, 0.285, 0.112)
    figure.add_artist(Rectangle((0.035, 0.816), 0.004, 0.094, transform=figure.transFigure,
                                facecolor=PALETTE["teaching-color"], edgecolor="none"))
    label(0.053, 0.887, "V6 分时调度" if family else "V6 SHUTTLE SCHEDULING", 10,
          color=PALETTE["teaching-color"], weight="bold")
    label(0.053, 0.846, "湘潭大学校园地图" if family else "Xiangtan University", 18, weight="bold")

    panel_top = 0.778
    row_height = 0.064
    card(0.035, panel_top - 0.178 - len(shown_lines) * row_height,
         0.285, 0.178 + len(shown_lines) * row_height)
    day_index = event["day_of_week"] - 1
    week = event["week"]
    period = f"{event['window_start']}–{event['window_end']}"
    total = sum(record["vehicles"] for record in shown_lines)
    if family:
        weekday = "一二三四五"[day_index]
        selection = f"第 {week} 周 · 周{weekday} · {period}"
        headline = f"投入 {total} 辆"
    else:
        weekday = ("Mon", "Tue", "Wed", "Thu", "Fri")[day_index]
        selection = f"Week {week} · {weekday} · {period}"
        headline = f"{total} buses in service"
    label(0.052, panel_top - 0.044, selection, 11, color=MUTED_TEXT)
    label(0.052, panel_top - 0.102, headline, 20, weight="bold")
    for index, record in enumerate(shown_lines):
        row_bottom = panel_top - 0.158 - (index + 1) * row_height
        line_id = record["line_id"]
        color = ROUTE_COLORS[line_id]
        card(0.052, row_bottom, 0.251, 0.051, fill="#ffffff", border=PALETTE["soft-divider"])
        figure.add_artist(Rectangle((0.052, row_bottom + 0.006), 0.003, 0.039,
                                    transform=figure.transFigure, facecolor=color, edgecolor="none"))
        label(0.064, row_bottom + 0.026, f"{line_id} 号线" if family else f"Route {line_id}", 11, weight="bold")
        vehicles = record["vehicles"]
        label(0.291, row_bottom + 0.026, f"{vehicles} 辆" if family else f"{vehicles} buses", 11,
              ha="right", color=color, weight="bold")


def render_map_preview(
    snapshot_dir, destination, *, week=None, day_of_week=1, window_start="07:30", line="all",
    write_description=False,
):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.collections import LineCollection
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle

    snapshot_dir = Path(snapshot_dir)
    validate_snapshot(snapshot_dir)
    schedule = read_json(snapshot_dir / "v6-scheduling.json")
    weeks = schedule['metadata']['weeks']
    times = [w['start'] for w in schedule['metadata']['windows']]
    if week is None:
        week = weeks[0]
    if week not in weeks:
        raise ValueError(f"教学周必须为 {weeks[0]}–{weeks[-1]}，收到 {week}")
    if day_of_week not in DAYS_OF_WEEK:
        raise ValueError(f"星期必须为 1（周一）至 5（周五），收到 {day_of_week}")
    if window_start not in times:
        raise ValueError(f"时段开始时间无效：{window_start}。可选：{'、'.join(times)}")
    if line != "all" and str(line) not in tuple(map(str, LINE_IDS)):
        raise ValueError(f"线路必须为 all、1、2 或 3，收到 {line}")
    roads = read_json(snapshot_dir / "road-edges.geojson")["features"]
    road_nodes = read_json(snapshot_dir / "road-nodes.geojson")["features"]
    locations = read_json(snapshot_dir / "locations.geojson")["features"]
    routes = read_json(snapshot_dir / "xiaobai-routes.geojson")["features"]
    stops = read_json(snapshot_dir / "xiaobai-stops.geojson")["features"]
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

    family, glyphs = _map_font()
    road_label, stop_label = ("校园道路", "摆渡车站点") if family else ("Campus roads", "Shuttle stops")
    figure = Figure(figsize=(11.2, 7), facecolor=PALETTE["map-background"])
    FigureCanvasAgg(figure)
    axis = figure.add_axes((0.32, 0.084, 0.655, 0.86))
    road_segments = [road["geometry"]["coordinates"] for road in roads]
    all_stop_points = [stop["geometry"]["coordinates"] for stop in stops]
    all_points = [point for segment in road_segments for point in segment] + all_stop_points
    all_points.extend(point for route in routes for point in route["geometry"]["coordinates"])
    all_points.extend(feature["geometry"]["coordinates"] for feature in (*locations, *road_nodes))
    xs, ys = zip(*all_points)
    x_span, y_span = max(xs) - min(xs), max(ys) - min(ys)
    axis.add_patch(Rectangle(
        (min(xs) - 0.08 * x_span, min(ys) - 0.08 * y_span), 1.16 * x_span, 1.16 * y_span,
        facecolor=PALETTE["campus-ground"], edgecolor=PALETTE["campus-frame-border"], linewidth=1.4, zorder=0,
    ))
    axis.add_collection(LineCollection(road_segments, colors=PALETTE["road-border"], linewidths=4.2,
                                       capstyle="round", joinstyle="round", zorder=1))
    axis.add_collection(LineCollection(road_segments, colors=PALETTE["road-surface"], linewidths=2.6,
                                       capstyle="round", joinstyle="round", zorder=2))
    widths = {1: 5.0, 2: 3.5, 3: 2.0}
    for record in shown_lines:
        line_id = record["line_id"]
        segments = [route["geometry"]["coordinates"] for route in shown_routes
                    if route["properties"]["line_id"] == line_id]
        axis.add_collection(LineCollection(
            segments, colors=ROUTE_COLORS[line_id], linewidths=widths[line_id] if all_lines else 3.5,
            capstyle="round", joinstyle="round", zorder=3,
        ))
    draw_map_landmarks(axis, locations, road_nodes, family, glyphs)
    longitudes, latitudes = zip(*(stop["geometry"]["coordinates"] for stop in shown_stops))
    axis.scatter(longitudes, latitudes, s=26, facecolors=PALETTE["xiaobai-stop-fill"], edgecolors=PALETTE["xiaobai-stop-border"],
                 linewidths=1.25, zorder=7)
    mean_latitude = sum(point[1] for point in all_stop_points) / len(all_stop_points)
    axis.set_aspect(1 / cos(radians(mean_latitude)))
    axis.set_xlim(min(xs) - 0.105 * x_span, max(xs) + 0.105 * x_span)
    axis.set_ylim(min(ys) - 0.105 * y_span, max(ys) + 0.105 * y_span)
    axis.set_axis_off()

    _draw_schedule_summary(figure, event, shown_lines, family)
    legend = [Line2D([], [], color=PALETTE["road-surface"], linewidth=3, label=road_label),
              Line2D([], [], color=PALETTE["xiaobai-stop-border"], marker="o", markerfacecolor=PALETTE["xiaobai-stop-fill"],
                     linestyle="none", label=stop_label)]
    figure.legend(handles=legend, loc="lower center", bbox_to_anchor=(0.6475, 0.033),
                  ncol=2, frameon=False, labelcolor=PALETTE["text-color"],
                  prop={"family": family or "DejaVu Sans", "size": 10})
    with atomic_path(destination) as temporary:
        figure.savefig(temporary, format="png", dpi=155)
    if write_description:
        write_json(Path(destination).with_name("description.json"), {"type": "campus-map"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot_dir", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--week", type=int)
    parser.add_argument("--day-of-week", type=int, default=1)
    parser.add_argument("--window-start", default="07:30")
    parser.add_argument("--line", default="all")
    parser.add_argument("--write-description", action="store_true", help="在图片同目录写入平台可视化标识")
    args = parser.parse_args()
    try:
        render_map_preview(args.snapshot_dir, args.destination, week=args.week, day_of_week=args.day_of_week,
                           window_start=args.window_start, line=args.line, write_description=args.write_description)
    except (KeyError, OSError, TypeError, ValueError) as error:
        print(f"N02 地图生成失败：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
