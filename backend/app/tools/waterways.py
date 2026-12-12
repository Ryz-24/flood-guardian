"""Waterways: is a point in (or right next to) a wadi bed?

Uses Overpass, the query service of OpenStreetMap (free, no key, shared by everyone:
we keep questions small and never repeat them).
"""
from __future__ import annotations

import html
import json
import math
import re

from shapely.geometry import LineString, Point

from app import config
from app.tools.common import ToolError, http_text, tool

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",                  # the main server
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",  # VK Maps: large, "free to use in any project"
    "https://overpass.kumi.systems/api/interpreter",            # volunteer backups,
    "https://overpass.private.coffee/api/interpreter",          # same OpenStreetMap data
]
WATERWAY_TYPES = "river|stream|wadi|brook"   # natural channels that can carry a flash flood (not canals or drains)
MAX_POINTS = 50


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

@tool("overpass (openstreetmap)")
def waterways_near(points, radius_m: int = 150) -> dict:
    """For each point: is there a natural waterway within radius_m metres, how far, and what is it called?"""
    _check_points(points)
    if not 10 <= radius_m <= 2000:
        raise ToolError("radius_m must be between 10 and 2000 metres")

    payload = _overpass(_query(points, radius_m))
    ways = [w for w in payload.get("elements", []) if w.get("type") == "way" and len(w.get("geometry", [])) >= 2]

    to_m = _to_metres(points[0][0])
    lines = [(w, LineString([to_m(g["lat"], g["lon"]) for g in w["geometry"]])) for w in ways]

    results = []
    for lat, lon in points:
        p = Point(to_m(lat, lon))
        nearest = min(((p.distance(line), w) for w, line in lines), default=None, key=lambda pair: pair[0])
        if nearest and nearest[0] <= radius_m:
            distance, w = nearest
            tags = w.get("tags", {})
            results.append({
                "lat": lat, "lon": lon, "in_wadi": True,
                "distance_m": round(distance),
                "waterway_name": tags.get("name:ar") or tags.get("name") or "بدون اسم",
                "waterway_type": tags.get("waterway"),
                "intermittent": tags.get("intermittent") == "yes",
            })
        else:
            results.append({"lat": lat, "lon": lon, "in_wadi": False, "distance_m": None,
                            "waterway_name": None, "waterway_type": None, "intermittent": None})

    return {"radius_m": radius_m, "any_in_wadi": any(r["in_wadi"] for r in results), "points": results}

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


@tool("overpass (openstreetmap)")
def road_crossings(line) -> dict:
    """Every place where the road `line` (a list of (lat, lon)) crosses a natural waterway, in order from the start."""
    if not line or len(line) < 2:
        raise ToolError("a road needs at least 2 points")
    _check_points(line[:MAX_POINTS])              # same coordinate check (on the first points)

    pts = _thin(line)
    coords = ",".join(f"{lat},{lon}" for lat, lon in pts)
    query = (
        "[out:json][timeout:25];("
        f'way(around:{CROSSING_SEARCH_M},{coords})[waterway~"^({WATERWAY_TYPES})$"];'
        f"node(around:{CROSSING_SEARCH_M},{coords})[ford=yes];"
        f"way(around:{CROSSING_SEARCH_M},{coords})[highway][bridge];"
        ");out geom;"
    )
    elements = _overpass(query).get("elements", [])

    lat0 = pts[0][0]
    to_m, to_latlon = _to_metres(lat0), _from_metres(lat0)
    route = LineString([to_m(lat, lon) for lat, lon in pts])

    def as_line(e):
        return LineString([to_m(g["lat"], g["lon"]) for g in e["geometry"]])

    has_shape = lambda e: e["type"] == "way" and len(e.get("geometry", [])) >= 2
    fords = [Point(to_m(e["lat"], e["lon"])) for e in elements if e["type"] == "node"]
    bridges = [as_line(e) for e in elements if has_shape(e) and "bridge" in e.get("tags", {})]
    waterways = [e for e in elements if has_shape(e) and "waterway" in e.get("tags", {})]

    crossings = []
    for w in waterways:
        tags = w.get("tags", {})
        for p in _crossing_points(route, as_line(w)):
            if any(f.distance(p) <= BRIDGE_FORD_M for f in fords):
                kind = "ford"
            elif any(b.distance(p) <= BRIDGE_FORD_M for b in bridges):
                kind = "bridge"
            else:
                kind = "unknown"
            lat, lon = to_latlon(p.x, p.y)
            crossings.append({
                "lat": round(lat, 5), "lon": round(lon, 5),
                "km_from_start": round(route.project(p) / 1000, 2),
                "waterway_name": tags.get("name:ar") or tags.get("name") or "بدون اسم",
                "waterway_type": tags.get("waterway"),
                "intermittent": tags.get("intermittent") == "yes",
                "kind": kind,
            })

    # OpenStreetMap often splits one wadi into several pieces, which would count the same
    # crossing twice: keep only crossings more than 50 m apart along the road.
    crossings.sort(key=lambda c: c["km_from_start"])
    unique = []
    for c in crossings:
        if not unique or c["km_from_start"] - unique[-1]["km_from_start"] > 0.05:
            unique.append(c)

    return {"route_km": round(route.length / 1000, 2), "count": len(unique), "crossings": unique}