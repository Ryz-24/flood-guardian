"""Waterways: is a point in (or right next to) a wadi bed?

Uses Overpass, the query service of OpenStreetMap (free, no key, shared by everyone:
we keep questions small and never repeat them).
"""
from __future__ import annotations

import html
import json
import math
import re

import pyogrio
from shapely.geometry import LineString, Point, box

from app import config
from app.tools.basins import GPKG
from app.tools.common import ToolError, http_text, tool

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",                  # the main server
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",  # VK Maps: large, "free to use in any project"
    "https://overpass.kumi.systems/api/interpreter",            # volunteer backups,
    "https://overpass.private.coffee/api/interpreter",          # same OpenStreetMap data
]
WATERWAY_TYPES = "river|stream|wadi|brook"   # natural channels that can carry a flash flood (not canals or drains)
MAX_POINTS = 50

# The backup for when every Overpass server is down: HydroRIVERS lines in data/processed/jordan_hydro.gpkg.
# They have no names, no bridges and no fords, and they are drawn on a ~460 m grid (15 arc-seconds),
# so a line can be a few hundred metres away from the real wadi bed. We allow for that.
SOURCE = "overpass (openstreetmap); backup: hydrorivers (local file)"
OVERPASS_NAME = "overpass (openstreetmap)"
LOCAL_NAME = "hydrorivers (hydrosheds, local file)"
LOCAL_POSITION_ERROR_M = 500


def _check_points(points) -> None:
    if not points:
        raise ToolError("no points given")
    if len(points) > MAX_POINTS:
        raise ToolError(f"too many points ({len(points)}), the limit is {MAX_POINTS}")
    for lat, lon in points:
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ToolError(f"impossible coordinate ({lat}, {lon})")


def _to_metres(lat0: float):
    """Return a function that turns (lat, lon) into (x, y) in metres, for the area around latitude lat0.
    One degree of latitude is about 110.5 km everywhere; one degree of longitude shrinks
    towards the poles, so we multiply by cos(latitude). Good enough for a few kilometres."""
    kx = 111_320 * math.cos(math.radians(lat0))
    ky = 110_540
    return lambda lat, lon: (lon * kx, lat * ky)


def _query(points, radius_m: int) -> str:
    """One Overpass question for all points: 'every natural waterway within radius_m of any point'."""
    parts = "".join(
        f'way(around:{radius_m},{lat},{lon})[waterway~"^({WATERWAY_TYPES})$"];' for lat, lon in points
    )
    return f"[out:json][timeout:25];({parts});out geom;"

def _read_overpass_answer(text: str) -> dict:
    """Overpass normally answers with JSON. Some servers wrap it inside a web page, and errors also
    come as a web page. Return the data, or raise ToolError with the server's own error message."""
    try:
        return json.loads(text)                                   # 1. plain JSON: the normal case
    except ValueError:
        pass
    error = re.search(r"Error</strong>:(.*?)</p>", text, re.S)    # 2. a web page with an error in it
    if error:
        raise ToolError(html.unescape(error.group(1)).strip()[:200])
    start, end = text.find("{"), text.rfind("}")                  # 3. a web page with JSON inside it
    if start != -1 and end > start:
        try:
            return json.loads(html.unescape(text[start:end + 1]))
        except ValueError:
            pass
    raise ToolError("the server answered with a web page instead of data")


def _overpass(query: str) -> dict:
    """Ask the main Overpass server. If it's busy, slow or broken, try the backups one by one."""
    problems = []
    for url in OVERPASS_URLS:
        try:
            text = http_text(
                "POST", url,
                data={"data": query},
                headers={"User-Agent": config.get("NOMINATIM_USER_AGENT") or "flood-guardian/0.1"},
                timeout=20,
                retries=0,                   # don't retry the same busy server: move to the next one
            )
            return _read_overpass_answer(text)
        except ToolError as e:
            problems.append(f"{url.split('/')[2]}: {e}")
    raise ToolError("all Overpass servers failed: " + "; ".join(problems))

# ---------------------------------------------------------------------------
# The local backup (HydroRIVERS)

_rivers = None


def _local_rivers():
    """The HydroRIVERS lines around Jordan, read once from the local file."""
    global _rivers
    if _rivers is None:
        if not GPKG.exists():
            raise ToolError("the local river file is missing: run  python scripts/prepare_basins.py")
        _rivers = pyogrio.read_dataframe(GPKG, layer="rivers")
    return _rivers


def _local_backup_ready(points, overpass_error: ToolError):
    """Return the local river lines if the backup can answer for these points.
    If it can't, raise one error that names BOTH problems (Overpass down + why the backup can't help)."""
    try:
        rivers = _local_rivers()
        w, s, e, n = rivers.total_bounds
        for lat, lon in points:
            if not (s <= lat <= n and w <= lon <= e):
                raise ToolError(f"({lat}, {lon}) is outside the local backup map, which only covers Jordan")
    except ToolError as local_error:
        raise ToolError(f"{overpass_error}; local backup: {local_error}")
    return rivers


def _local_lines(rows) -> list:
    """HydroRIVERS rows → the same (coords, info) pairs that _overpass_lines gives."""
    pairs = []
    for geom, upland in zip(rows.geometry, rows["UPLAND_SKM"]):
        for part in getattr(geom, "geoms", [geom]):                  # a line can come in pieces
            pairs.append(([(lat, lon) for lon, lat in part.coords], {
                "waterway_name": "بدون اسم",           # HydroRIVERS has no names
                "waterway_type": "drainage line",       # a valley line computed from height data
                "intermittent": None,                   # unknown
                "upland_km2": round(float(upland)),     # how much land drains into it
            }))
    return pairs


def _overpass_lines(elements) -> list:
    """Overpass waterway elements → (coords, info) pairs, coords as [(lat, lon), ...]."""
    pairs = []
    for e in elements:
        if e.get("type") == "way" and len(e.get("geometry", [])) >= 2 and "waterway" in e.get("tags", {}):
            tags = e["tags"]
            pairs.append(([(g["lat"], g["lon"]) for g in e["geometry"]], {
                "waterway_name": tags.get("name:ar") or tags.get("name") or "بدون اسم",
                "waterway_type": tags.get("waterway"),
                "intermittent": tags.get("intermittent") == "yes",
                "upland_km2": None,
            }))
    return pairs


def _degrees(metres: float, lat: float) -> tuple[float, float]:
    """How many degrees of (latitude, longitude) make `metres` near latitude `lat`."""
    return metres / 110_540, metres / (111_320 * math.cos(math.radians(lat)))


# ---------------------------------------------------------------------------
# Is a point in a wadi?

@tool(SOURCE)
def waterways_near(points, radius_m: int = 150) -> dict:
    """For each point: is there a natural waterway within radius_m metres, how far, and what is it called?
    Asks Overpass first; if every Overpass server is down, uses the local HydroRIVERS map instead."""
    _check_points(points)
    if not 10 <= radius_m <= 2000:
        raise ToolError("radius_m must be between 10 and 2000 metres")

    note, extra_m = None, 0
    try:
        candidates = _overpass_lines(_overpass(_query(points, radius_m)).get("elements", []))
        answered_by = OVERPASS_NAME
    except ToolError as e:                                           # every Overpass server failed
        rivers = _local_backup_ready(points, e)
        answered_by, extra_m = LOCAL_NAME, LOCAL_POSITION_ERROR_M
        note = (f"Overpass was down ({str(e)[:120]}). Used the local HydroRIVERS map: no names, only streams "
                f"draining 10 km2 or more, lines can be ~{extra_m} m off, so a wadi within "
                f"{radius_m + extra_m} m counts.")
        hits = set()
        for lat, lon in points:
            dlat, dlon = _degrees(radius_m + extra_m, lat)
            hits.update(int(i) for i in rivers.sindex.query(box(lon - dlon, lat - dlat, lon + dlon, lat + dlat)))
        candidates = _local_lines(rivers.iloc[sorted(hits)])

    to_m = _to_metres(points[0][0])
    lines = [(LineString([to_m(lat, lon) for lat, lon in coords]), info) for coords, info in candidates]

    results = []
    for lat, lon in points:
        p = Point(to_m(lat, lon))
        nearest = min(((p.distance(line), info) for line, info in lines), default=None, key=lambda pair: pair[0])
        if nearest and nearest[0] <= radius_m + extra_m:
            distance, info = nearest
            results.append({"lat": lat, "lon": lon, "in_wadi": True, "distance_m": round(distance), **info})
        else:
            results.append({"lat": lat, "lon": lon, "in_wadi": False, "distance_m": None, "waterway_name": None,
                            "waterway_type": None, "intermittent": None, "upland_km2": None})

    return {"answered_by": answered_by, "note": note, "radius_m": radius_m,
            "any_in_wadi": any(r["in_wadi"] for r in results), "points": results}


# ---------------------------------------------------------------------------
# Road crossings: where a road crosses a wadi, and whether it's a bridge or a ford.

CROSSING_SEARCH_M = 30     # look for waterways within 30 m of the road line
BRIDGE_FORD_M = 40         # a bridge or ford this close to a crossing belongs to it
MAX_LINE_POINTS = 200      # longer roads are thinned out (Overpass questions must stay small)


def _from_metres(lat0: float):
    """The reverse of _to_metres: (x, y) in metres → (lat, lon)."""
    kx = 111_320 * math.cos(math.radians(lat0))
    ky = 110_540
    return lambda x, y: (y / ky, x / kx)


def _thin(line, max_points: int = MAX_LINE_POINTS) -> list:
    """A real road can have thousands of points. Keep every n-th one, and always the last one."""
    if len(line) <= max_points:
        return list(line)
    step = math.ceil(len(line) / max_points)
    thinned = list(line[::step])
    if thinned[-1] != line[-1]:
        thinned.append(line[-1])
    return thinned


def _crossing_points(route: LineString, waterway: LineString) -> list[Point]:
    """Where two lines meet: usually one point, several if the road zigzags,
    or a short overlapping piece (then one point in it is enough)."""
    hit = route.intersection(waterway)
    if hit.is_empty:
        return []
    if hit.geom_type == "Point":
        return [hit]
    if hit.geom_type == "MultiPoint":
        return list(hit.geoms)
    return [hit.representative_point()]


@tool(SOURCE)
def road_crossings(line) -> dict:
    """Every place where the road `line` (a list of (lat, lon)) crosses a natural waterway, in order from the start.
    Asks Overpass first; if every Overpass server is down, uses the local HydroRIVERS map instead
    (then every crossing is kind "unknown", because HydroRIVERS knows nothing about bridges or fords)."""
    if not line or len(line) < 2:
        raise ToolError("a road needs at least 2 points")
    _check_points(line[:MAX_POINTS])              # same coordinate check (on the first points)

    pts = _thin(line)
    lat0 = pts[0][0]
    to_m, to_latlon = _to_metres(lat0), _from_metres(lat0)
    route = LineString([to_m(lat, lon) for lat, lon in pts])

    note, fords, bridges = None, [], []
    try:
        coords = ",".join(f"{lat},{lon}" for lat, lon in pts)
        query = (
            "[out:json][timeout:25];("
            f'way(around:{CROSSING_SEARCH_M},{coords})[waterway~"^({WATERWAY_TYPES})$"];'
            f"node(around:{CROSSING_SEARCH_M},{coords})[ford=yes];"
            f"way(around:{CROSSING_SEARCH_M},{coords})[highway][bridge];"
            ");out geom;"
        )
        elements = _overpass(query).get("elements", [])
        answered_by = OVERPASS_NAME
        candidates = _overpass_lines(elements)
        fords = [Point(to_m(e["lat"], e["lon"])) for e in elements if e["type"] == "node"]
        bridges = [LineString([to_m(g["lat"], g["lon"]) for g in e["geometry"]]) for e in elements
                   if e["type"] == "way" and len(e.get("geometry", [])) >= 2 and "bridge" in e.get("tags", {})]
    except ToolError as e:                                           # every Overpass server failed
        rivers = _local_backup_ready(pts, e)
        answered_by = LOCAL_NAME
        note = (f"Overpass was down ({str(e)[:120]}). Used the local HydroRIVERS map: no names, no bridges or "
                f"fords (every crossing is 'unknown'), only streams draining 10 km2 or more.")
        road_deg = LineString([(lon, lat) for lat, lon in pts])
        candidates = _local_lines(rivers.iloc[sorted(int(i) for i in rivers.sindex.query(road_deg, predicate="intersects"))])

    crossings = []
    for coords_ll, info in candidates:
        for p in _crossing_points(route, LineString([to_m(lat, lon) for lat, lon in coords_ll])):
            if any(f.distance(p) <= BRIDGE_FORD_M for f in fords):
                kind = "ford"
            elif any(b.distance(p) <= BRIDGE_FORD_M for b in bridges):
                kind = "bridge"
            else:
                kind = "unknown"
            lat, lon = to_latlon(p.x, p.y)
            crossings.append({"lat": round(lat, 5), "lon": round(lon, 5),
                              "km_from_start": round(route.project(p) / 1000, 2), **info, "kind": kind})

    # One wadi is often split into several pieces, which would count the same crossing
    # twice: keep only crossings more than 50 m apart along the road.
    crossings.sort(key=lambda c: c["km_from_start"])
    unique = []
    for c in crossings:
        if not unique or c["km_from_start"] - unique[-1]["km_from_start"] > 0.05:
            unique.append(c)

    return {"answered_by": answered_by, "note": note, "route_km": round(route.length / 1000, 2),
            "count": len(unique), "crossings": unique}
