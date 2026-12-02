"""Campus landmarks and labels styled after the Leaflet map."""

from .map_theme import PALETTE

LOCATION_COLORS = {
    "teaching": PALETTE["teaching-color"],
    "dormitory": PALETTE["dormitory-color"],
    "dining": PALETTE["dining-color"],
    "other": PALETTE["other-location-color"],
}
MARKER_OUTLINE = PALETTE["location-marker-outline"]

# The same outlines as the webpage's location icons, in its 32 px viewbox.
ICON_STROKES = {
    "teaching": (
        ((6, 26), (26, 26)), ((8, 26), (8, 13), (16, 7), (24, 13), (24, 26)),
        ((12, 15), (20, 15)), ((12, 19), (15, 19)), ((17, 19), (20, 19)),
        ((12, 23), (15, 23)), ((17, 23), (20, 23)),
    ),
    "dormitory": (
        ((7, 26), (7, 13), (16, 6), (25, 13), (25, 26)),
        ((11, 26), (11, 16), (21, 16), (21, 26)), ((14, 26), (14, 20), (18, 20), (18, 26)),
    ),
    "dining": (
        ((9, 6), (9, 15), (13, 15), (13, 6)), ((11, 15), (11, 26)),
        ((22, 6), (22, 26)), ((22, 6), (19, 8), (18, 12), (19, 15), (22, 17)),
    ),
    "other": (((16, 11), (16, 21)), ((11, 16), (21, 16))),
}

# CampusMap.vue's label offsets adapted for the PNG map area, y positive upwards.
LABEL_PLACEMENTS = {
    "C07": (-10, 0, "right", "center"), "D01": (-10, 0, "right", "center"),
    "D02": (10, -6, "left", "center"), "D03": (10, -5, "left", "center"),
    "T01": (0, -9, "center", "top"), "T02": (-10, 13, "right", "center"),
    "T03": (10, 6, "left", "center"), "T04": (0, -9, "center", "top"),
    "T06": (-10, 0, "right", "center"), "T07": (-10, -6, "right", "center"),
    "T08": (10, -10, "left", "center"), "T09": (-10, 6, "right", "center"),
    "T10": (10, 10, "left", "center"), "T11": (0, 12, "center", "bottom"),
    "T12": (-10, 0, "right", "center"), "T13": (-10, -10, "right", "center"),
    "T14": (-10, 0, "right", "center"), "T15": (-10, 0, "right", "center"),
}


def _location_icon(category):
    from matplotlib.lines import Line2D
    from matplotlib.offsetbox import DrawingArea
    from matplotlib.patches import Circle, FancyBboxPatch, RegularPolygon

    style = {"facecolor": LOCATION_COLORS[category], "edgecolor": MARKER_OUTLINE, "linewidth": 1.25}
    if category == "teaching":
        badge = FancyBboxPatch((1, 1), 12, 12, boxstyle="round,pad=0,rounding_size=4", **style)
    elif category == "dormitory":
        badge = RegularPolygon((7, 7), 6, radius=6.6, **style)
    else:
        badge = Circle((7, 7), radius=6.25, **style)
    icon = DrawingArea(14, 14)
    icon.add_artist(badge)
    if category == "other":
        icon.add_artist(Circle((7, 7), radius=2.9, facecolor="none", edgecolor="white", linewidth=0.7))
    for stroke in ICON_STROKES[category]:
        x, y = zip(*stroke)
        icon.add_artist(Line2D([1.6 + 0.3375 * value for value in x], [12.4 - 0.3375 * value for value in y],
                               color="white", linewidth=0.7, solid_capstyle="round", solid_joinstyle="round"))
    return icon


def draw_map_landmarks(axis, locations, road_nodes, family, glyphs):
    from matplotlib.offsetbox import AnnotationBbox

    for is_endpoint, area, fill, border in (
        (False, 9, PALETTE["muted-text"], PALETTE["junction-color"]),
        (True, 18, PALETTE["endpoint-color"], PALETTE["endpoint-stroke"]),
    ):
        points = [node["geometry"]["coordinates"] for node in road_nodes
                  if (node["properties"]["node_type"] == "endpoint") == is_endpoint]
        if points:
            x, y = zip(*points)
            axis.scatter(x, y, s=area, facecolors=fill, edgecolors=border, linewidths=0.75, zorder=4)

    for place in locations:
        props = place["properties"]
        category = props["location_category"]
        if category not in LOCATION_COLORS:
            category = "other"
        point = place["geometry"]["coordinates"]
        axis.add_artist(AnnotationBbox(_location_icon(category), point, frameon=False, pad=0, zorder=5))
        location_id, name = props["location_id"], props["location_name"]
        label = name if all(ord(char) in glyphs for char in name) else location_id
        dx, dy, ha, va = LABEL_PLACEMENTS.get(location_id, (10, 0, "left", "center"))
        axis.annotate(label, point, xytext=(dx, dy), textcoords="offset points", ha=ha, va=va,
                      fontsize=5.6, weight="bold", fontfamily=family or "DejaVu Sans",
                      color=LOCATION_COLORS["dormitory"] if category == "dormitory" else PALETTE["location-label-color"],
                      bbox={"boxstyle": "round,pad=0.16", "facecolor": MARKER_OUTLINE,
                            "edgecolor": "none", "alpha": 0.92}, zorder=6)
