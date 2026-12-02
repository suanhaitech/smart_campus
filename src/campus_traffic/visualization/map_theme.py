"""Load the map colors shared with the campus web app."""

from pathlib import Path

from .read_visualization_inputs import read_json

PALETTE = read_json(Path(__file__).resolve().parents[1] / "campus-map/src/map-palette.json")
