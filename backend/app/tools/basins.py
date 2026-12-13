"""Basins: which land drains into a spot? ("If it rains THERE, the water comes HERE.")

A flash flood can hit a dry, sunny wadi because of rain 30 km upstream. So before judging
a trip spot we need the whole area whose rainwater flows down to it: its upstream basin.

Uses HydroBASINS level 12 (HydroSHEDS): the land cut into small drainage pieces, each one
knowing which piece its water flows into next (NEXT_DOWN). The file is local and small:
data/processed/jordan_hydro.gpkg, made once by scripts/prepare_basins.py. No internet needed.
"""
from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyogrio
from shapely import make_valid
from shapely.geometry import Point, mapping

from app.tools.common import ToolError, tool

BACKEND = Path(__file__).resolve().parents[2]
GPKG = BACKEND / "data" / "processed" / "jordan_hydro.gpkg"
SOURCE = "hydrobasins level 12 (hydrosheds, local file)"
MAX_SAMPLES = 50              # the weather tools take at most 50 points
OUTLINE_TOLERANCE_DEG = 0.003  # about 300 m: enough detail for the map, keeps the answer small

_basins = None                # the file is read once, then kept in memory
_next_down = None


def everything_upstream(seeds: set, next_down: dict) -> set:
    """Every basin whose water ends up in one of the seed basins (seeds included).

    next_down maps a basin id to the id of the basin its water flows into (0 = nowhere: sea or sink).
    We flip that map ("who flows into me?") and walk it backwards from the seeds."""
    flows_in = defaultdict(list)
    for basin, down in next_down.items():
        if down:
            flows_in[down].append(basin)
    found, todo = set(seeds), list(seeds)
    while todo:
        for up in flows_in[todo.pop()]:
            if up not in found:
                found.add(up)
                todo.append(up)
    return found


def _spread_points(points: list, k: int, first: int = 0) -> list:
    """Choose k of the (lat, lon) points, spread over the whole area.

    Start with points[first] (the spot itself), then keep adding the point that is farthest from
    every point chosen so far. Same answer every time (no randomness)."""
    pts = np.asarray(points, dtype=float)
    if len(pts) <= k:
        order = [first] + [i for i in range(len(pts)) if i != first]
    else:
        scale = math.cos(math.radians(pts[:, 0].mean()))     # longitude degrees are shorter here
        xy = np.column_stack([pts[:, 1] * scale, pts[:, 0]])
        order = [first]
        dist = np.hypot(*(xy - xy[first]).T)                  # distance of every point to the chosen set
        while len(order) < k:
            i = int(dist.argmax())
            order.append(i)
            dist = np.minimum(dist, np.hypot(*(xy - xy[i]).T))
    return [[round(float(pts[i, 0]), 5), round(float(pts[i, 1]), 5)] for i in order]


def _load():
    global _basins, _next_down
    if _basins is None:
        if not GPKG.exists():
            raise ToolError("basin file missing: run  python scripts/prepare_basins.py  first")
        _basins = pyogrio.read_dataframe(GPKG, layer="basins")
        _next_down = dict(zip(_basins["HYBAS_ID"], _basins["NEXT_DOWN"]))
    return _basins, _next_down


@tool(SOURCE)
def upstream_basin(lat: float, lon: float, samples: int = 20) -> dict:
    """The land that drains into (lat, lon): its size, outline, and sample points for the rain tools."""
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ToolError(f"impossible coordinate ({lat}, {lon})")
    if not 1 <= samples <= MAX_SAMPLES:
        raise ToolError(f"samples must be between 1 and {MAX_SAMPLES}")
    basins, next_down = _load()

    hits = basins.sindex.query(Point(lon, lat), predicate="intersects")
    if len(hits) == 0:
        raise ToolError(f"({lat}, {lon}) is outside the basin map (Jordan and the land that drains into it)")
    spot = basins.iloc[int(hits[0])]

    up = basins[basins["HYBAS_ID"].isin(everything_upstream({spot["HYBAS_ID"]}, next_down))]
    up = up.reset_index(drop=True)
    first = int(np.flatnonzero(up["HYBAS_ID"].to_numpy() == spot["HYBAS_ID"])[0])
    inside = up.geometry.representative_point()             # one point surely inside each piece
    sample_points = _spread_points(list(zip(inside.y, inside.x)), samples, first)

    outline = make_valid(up.geometry.union_all()).simplify(OUTLINE_TOLERANCE_DEG, preserve_topology=True)
    w, s, e, n = up.total_bounds
    return {
        "basin_id": int(spot["HYBAS_ID"]),
        "pieces": len(up),
        "area_km2": round(float(up["SUB_AREA"].sum()), 1),
        "hydrobasins_up_area_km2": round(float(spot["UP_AREA"]), 1),  # HydroBASINS' own number: should match
        "bounds": [round(float(v), 4) for v in (w, s, e, n)],          # west, south, east, north
        "sample_points": sample_points,                                # [lat, lon], the spot's own piece first
        "outline": mapping(outline),                                   # GeoJSON: [lon, lat] order!
    }
