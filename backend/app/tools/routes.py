"""Roads: driving routes between two places, and a Google Maps link that opens a route.

road_routes asks OpenRouteService for the fastest driving route and,
when the trip is short enough, up to 2 more alternatives. Our tools then check every route for
wadi crossings (road_crossings), and the risk code compares them. This file only FETCHES routes:
it never judges which one is better.

maps_link builds a normal Google Maps address (no key, no Google API call). Opening it on a phone
shows the route ready to drive.
"""
from __future__ import annotations

import math
from urllib.parse import urlencode

from app import config
from app.tools.common import ToolError, http_json, tool

# ORS moved to api.heigit.org in 2026; the old api.openrouteservice.org address is switched off.
ORS_URL = "https://api.heigit.org/openrouteservice/v2/directions/{profile}/geojson"
MAX_ALTERNATIVES = 3            # ORS gives at most 3 routes in total
# ORS looks for a road within 350 m of each point. Wadis and pinned trail spots are often further away.
# When it says so ("could not find routable point", error 2010), we ask again with its widest search and
# say how far the road ends from the point (the rest is on foot). Further than this is no road trip:
MAX_ROAD_GAP_KM = 15
ALTERNATIVES_MAX_KM = 100       # ORS only computes alternatives for routes up to 100 km
MAPS_MAX_WAYPOINTS = 3          # Google Maps links: 3 stops in between on phones (9 on computers)
SAME_ROUTE_KM = 0.5             # two routes this close in length and time are the same choice
SAME_ROUTE_MIN = 1


def _check(point, name: str) -> tuple[float, float]:
    try:
        lat, lon = float(point[0]), float(point[1])
    except (TypeError, ValueError, IndexError):
        raise ToolError(f"{name} must be (lat, lon)")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ToolError(f"impossible coordinate for {name}: ({lat}, {lon})")
    return lat, lon


def _straight_km(a, b) -> float:
    """Distance as the crow flies (haversine). A road is always at least this long."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def latlon_points(line: dict) -> list[tuple[float, float]]:
    """A GeoJSON LineString ([lon, lat] pairs) → [(lat, lon), ...], the order road_crossings wants."""
    return [(lat, lon) for lon, lat, *_ in line["coordinates"]]


def _ask_ors(profile: str, body: dict) -> dict:
    key = config.get("ORS_API_KEY").strip()
    if not key:
        raise ToolError("ORS_API_KEY is empty in .env")
    return http_json("POST", ORS_URL.format(profile=profile), json=body,
                     headers={"Authorization": key, "Content-Type": "application/json"})


@tool("openrouteservice (driving)")
def road_routes(origin, dest, alternatives: int = 3) -> dict:
    """Driving routes from origin to dest (both (lat, lon)), fastest first. Each route's `line` is GeoJSON."""
    a, b = _check(origin, "origin"), _check(dest, "dest")
    if not 1 <= int(alternatives) <= MAX_ALTERNATIVES:
        raise ToolError(f"alternatives must be between 1 and {MAX_ALTERNATIVES}")

    body = {"coordinates": [[a[1], a[0]], [b[1], b[0]]], "instructions": False}   # ORS needs [lon, lat]
    note = None
    want_more = alternatives > 1
    if want_more and _straight_km(a, b) > ALTERNATIVES_MAX_KM * 0.9:
        want_more, note = False, f"only one route: ORS gives alternatives only for trips up to {ALTERNATIVES_MAX_KM} km"
    if want_more:
        body["alternative_routes"] = {"target_count": int(alternatives), "share_factor": 0.6, "weight_factor": 1.6}

    def ask() -> dict:
        nonlocal note
        try:
            return _ask_ors("driving-car", body)
        except ToolError as e:
            if "alternative_routes" not in body or "exceed" not in str(e).lower():
                raise
            body.pop("alternative_routes")    # the road turned out longer than 100 km: ask for one route
            note = f"only one route: the road is longer than {ALTERNATIVES_MAX_KM} km, the limit for alternatives"
            return _ask_ors("driving-car", body)

    widened = False
    try:
        answer = ask()
    except ToolError as e:
        if "2010" not in str(e) and "routable point" not in str(e).lower():
            raise
        body["radiuses"] = [-1, -1]           # -1 = ORS's widest search around each point
        widened = True
        answer = ask()

    routes = []
    for i, feature in enumerate(answer.get("features", []), start=1):
        summary = feature.get("properties", {}).get("summary", {})
        routes.append({
            "id": f"r{i}",
            "duration_min": round(summary.get("duration", 0) / 60),
            "distance_km": round(summary.get("distance", 0) / 1000, 1),
            "line": feature["geometry"],        # GeoJSON LineString, [lon, lat] order
        })
    if not routes:
        raise ToolError("OpenRouteService found no driving route between these points")
    routes.sort(key=lambda r: r["duration_min"])

    # ORS sometimes returns two alternatives that differ only by a few metres of road. Offering
    # both would look like two choices when there is one: keep the first of any such pair.
    kept = []
    for r in routes:
        if not any(abs(r["distance_km"] - k["distance_km"]) <= SAME_ROUTE_KM
                   and abs(r["duration_min"] - k["duration_min"]) <= SAME_ROUTE_MIN for k in kept):
            kept.append(r)
    for i, r in enumerate(kept, start=1):       # r1 is always the fastest
        r["id"] = f"r{i}"
    gaps = None
    if widened:                                 # how far the road starts and ends from the asked points
        line = kept[0]["line"]["coordinates"]
        gaps = {"start_km": round(_straight_km(a, (line[0][1], line[0][0])), 1),
                "destination_km": round(_straight_km(b, (line[-1][1], line[-1][0])), 1)}
        if max(gaps.values()) > MAX_ROAD_GAP_KM:
            raise ToolError(f"the nearest road is {max(gaps.values())} km from a trip point: no driving route to it")
        note = (note + "; " if note else "") + (
            f"no road right at the point: the road ends {gaps['destination_km']} km from the destination "
            f"(and starts {gaps['start_km']} km from the start); the rest is on foot")
    return {"count": len(kept), "note": note, "dropped_duplicates": len(routes) - len(kept),
            "road_gap_km": gaps, "routes": kept}


def maps_link(origin, dest, waypoints=(), mode: str = "driving") -> str:
    """A Google Maps link that opens the route from origin to dest (through the waypoints, in order).
    Not a tool call: it calls no service, it only builds an address. Raises ValueError on bad input."""
    if mode not in ("driving", "walking"):
        raise ValueError("mode must be 'driving' or 'walking'")
    try:
        pts = [_check(origin, "origin"), _check(dest, "dest")] + [_check(w, "waypoint") for w in waypoints]
    except ToolError as e:
        raise ValueError(str(e))
    if len(pts) - 2 > MAPS_MAX_WAYPOINTS:
        raise ValueError(f"at most {MAPS_MAX_WAYPOINTS} waypoints (Google Maps on phones shows no more)")
    fmt = lambda p: f"{p[0]:.6f},{p[1]:.6f}"
    params = {"api": "1", "origin": fmt(pts[0]), "destination": fmt(pts[1]), "travelmode": mode}
    if len(pts) > 2:
        params["waypoints"] = "|".join(fmt(p) for p in pts[2:])
    return "https://www.google.com/maps/dir/?" + urlencode(params)   # encodes "," as %2C and "|" as %7C


def pin_link(point) -> str:
    """A Google Maps link that opens a pin on one spot. Used for high ground off any path: Google can
    only give directions along roads and trails, so a directions link there shows detours or nothing.
    Raises ValueError on bad input."""
    try:
        lat, lon = _check(point, "point")
    except ToolError as e:
        raise ValueError(str(e))
    return "https://www.google.com/maps/search/?" + urlencode({"api": "1", "query": f"{lat:.6f},{lon:.6f}"})
