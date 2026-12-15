"""Exits: the nearest higher ground a group can walk to from a spot in (or near) a wadi.

How:
1. 48 test points on 4 rings around the spot (120, 250, 400 and 600 m away, every 30 degrees);
   Open-Meteo gives the height of all of them in one request.
2. Keep the points at least `min_climb_m` higher than the spot (height above the wadi bed is
   what matters in a flash flood).
3. Drop any point whose way there CROSSES a mapped wadi (from OpenStreetMap through Overpass):
   sending people across the wadi bed is the worst possible advice in a flood.
4. Prefer slopes a group can climb: points steeper than 50 % are only used if nothing else is left.
5. For the 3 quickest-looking points, OpenRouteService looks for a walking (hiking) path; we keep
   the quickest. If none reaches the point, we use the straight line and say so.

Walking time is never shorter than a hiking rule of thumb: 2.5 km/h on rough ground plus one
minute for every 10 m climbed (walking-route services underestimate climbing).

Limits we state honestly: heights come from a ~90 m grid, so a ledge or a cliff can be missed or
look gentler than it is. A "higher point" is a direction to look, not a guarantee.
"""
from __future__ import annotations

import math

from shapely.geometry import LineString, Point

from app.tools.common import ToolError, tool
from app.tools.routes import _ask_ors, pin_link
from app.tools.waterways import _from_metres, _overpass, _overpass_lines, _query, _to_metres
from app.tools.weather import elevation

RADII_M = (120, 250, 400, 600)
DIRECTIONS = 12                  # every 30 degrees
MAX_PATH_CHECKS = 3              # walking routes asked for (ORS has a per-minute limit)
STRAIGHT_KMH = 2.5               # rough ground, no path: slow
MIN_PER_10M_CLIMB = 1            # plus one minute for every 10 m up (a common hiking rule)
STEEP_PERCENT = 30               # above this, warn: hard for children and older people
TOO_STEEP_PERCENT = 50           # above this, only used when nothing gentler exists
SPOT_ZONE_M = 30                 # the wadi the spot itself is on doesn't count as "crossing" this close
PATH_SNAP_M = 40                 # a walking path must start and end this close to the points asked for


def _ring_points(lat: float, lon: float) -> list[tuple[float, float]]:
    to_m, to_latlon = _to_metres(lat), _from_metres(lat)
    x0, y0 = to_m(lat, lon)
    points = []
    for r in RADII_M:
        for i in range(DIRECTIONS):
            a = 2 * math.pi * i / DIRECTIONS
            plat, plon = to_latlon(x0 + r * math.sin(a), y0 + r * math.cos(a))
            points.append((round(plat, 6), round(plon, 6)))
    return points


def _estimate_min(distance_m: float, climb_m: float) -> int:
    return max(1, round(distance_m / 1000 / STRAIGHT_KMH * 60 + climb_m / 10 * MIN_PER_10M_CLIMB))


def _wadi_lines(lat: float, lon: float, to_m):
    """Mapped wadis around the spot as lines in metres, or (None, why) if Overpass can't answer."""
    try:
        payload = _overpass(_query([(lat, lon)], RADII_M[-1] + 100))
    except ToolError as e:
        return None, f"not checked: Overpass was down ({str(e)[:80]})"
    lines = [LineString([to_m(a, b) for a, b in coords]) for coords, _ in _overpass_lines(payload.get("elements", []))]
    return lines, None


def _crosses_wadi(spot_xy, goal_xy, lines) -> bool:
    """Does the straight way from the spot to the goal cross a wadi (away from the spot's own wadi)?"""
    way, near_spot = LineString([spot_xy, goal_xy]), Point(spot_xy).buffer(SPOT_ZONE_M)
    return any(not (hit := way.intersection(line)).is_empty and not near_spot.contains(hit) for line in lines)


def _walk(start, goal, to_m) -> dict | None:
    """A walking path from start to goal ((lat, lon) each), or None if ORS has none that reaches them."""
    try:
        answer = _ask_ors("foot-hiking", {"coordinates": [[start[1], start[0]], [goal[1], goal[0]]],
                                          "instructions": False})
    except ToolError:
        return None
    features = answer.get("features") or []
    if not features:
        return None
    coords = features[0]["geometry"]["coordinates"]
    # ORS moves points to the nearest mapped path. If it had to move them far, the path doesn't really
    # go from our spot to our exit (e.g. both points were moved onto the same road).
    for (plon, plat, *_), wanted in ((coords[0], start), (coords[-1], goal)):
        if math.dist(to_m(plat, plon), to_m(*wanted)) > PATH_SNAP_M:
            return None
    summary = features[0].get("properties", {}).get("summary", {})
    return {"path_min": summary.get("duration", 0) / 60, "distance_m": round(summary.get("distance", 0)),
            "route": features[0]["geometry"]}


@tool("open-meteo elevation + overpass + openrouteservice (walking)")
def find_exit(lat: float, lon: float, min_climb_m: float = 15) -> dict:
    """The nearest point at least `min_climb_m` higher than (lat, lon), without crossing a wadi, and how to walk there."""
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ToolError(f"impossible coordinate ({lat}, {lon})")
    if not 5 <= min_climb_m <= 200:
        raise ToolError("min_climb_m must be between 5 and 200")

    ring = _ring_points(lat, lon)
    heights = elevation([(lat, lon)] + ring)
    if not heights["ok"]:
        raise ToolError(f"could not get heights: {heights['error']}")
    heights_from = heights.get("source")                     # Open-Meteo, or the backup when it refused
    base, *others = heights["data"]["elevations_m"]

    to_m = _to_metres(lat)
    spot_xy = to_m(lat, lon)
    candidates = []
    for point, h in zip(ring, others):
        climb = h - base
        if climb >= min_climb_m:
            xy = to_m(*point)
            distance = math.dist(spot_xy, xy)
            candidates.append({"point": point, "xy": xy, "distance": distance, "climb": climb,
                               "slope": climb / distance * 100, "estimate": _estimate_min(distance, climb)})
    if not candidates:
        return {"found": False, "spot_elevation_m": base, "min_climb_m": min_climb_m,
                "note": f"no ground {min_climb_m} m higher within {RADII_M[-1]} m on the ~90 m height grid"}

    lines, crossing_check = _wadi_lines(lat, lon, to_m)
    across = 0
    if lines is not None:
        same_side = [c for c in candidates if not _crosses_wadi(spot_xy, c["xy"], lines)]
        across = len(candidates) - len(same_side)
        if not same_side:
            return {"found": False, "spot_elevation_m": base, "min_climb_m": min_climb_m, "candidates_across_wadi": across,
                    "note": "every higher point found is across a wadi: do not cross; follow official guidance"}
        candidates = same_side
        crossing_check = "no mapped wadi crossed on the way"

    gentle = [c for c in candidates if c["slope"] <= TOO_STEEP_PERCENT]
    pool = sorted(gentle or candidates, key=lambda c: (c["estimate"], c["distance"]))

    best = None
    for c in pool[:MAX_PATH_CHECKS]:
        path = _walk((lat, lon), c["point"], to_m)
        if path:
            minutes = max(round(path["path_min"]), c["estimate"])     # never quicker than the hiking rule
            if best is None or minutes < best["walk_min"]:
                best = c | path | {"walk_min": minutes, "source": "walking path (openrouteservice)"}
    if best is None:
        c = pool[0]
        best = c | {"distance_m": round(c["distance"]), "walk_min": c["estimate"],
                    "route": {"type": "LineString", "coordinates": [[lon, lat], [c["point"][1], c["point"][0]]]},
                    "source": "straight line: no mapped path, check the way on site"}

    exit_lat, exit_lon = best["point"]
    return {
        "found": True,
        "exit_lat": exit_lat, "exit_lon": exit_lon,
        "climb_m": round(best["climb"], 1),
        "spot_elevation_m": base,
        "distance_m": best["distance_m"],
        "walk_min": best["walk_min"],
        "slope_percent": round(best["slope"]),
        "steep": best["slope"] > STEEP_PERCENT,
        "route": best["route"],                           # GeoJSON LineString, [lon, lat]
        "route_source": best["source"],
        "wadi_crossing_check": crossing_check,
        "candidates_across_wadi": across,
        "candidates_too_steep": len(candidates) - len(gentle),
        "maps_link": pin_link((exit_lat, exit_lon)),       # a pin: there is no road or trail to give directions on
        "note": "heights from a ~90 m grid: check the way and the ground on site",
        "heights_from": heights_from,
    }
