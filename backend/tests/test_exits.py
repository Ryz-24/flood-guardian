"""Tests for find_exit. Offline tests give it made-up heights, wadis and walking routes (inside the
test only). The live test asks the real services about a point on Wadi Mujib (needs ORS_API_KEY)."""
import math

import pytest

from app import config
from app.tools import exits
from app.tools.common import ToolError
from app.tools.exits import RADII_M, _ring_points, find_exit

SPOT = (31.44513, 35.70185)        # on Wadi Mujib
# Ring point j: ring = j // 12 (120, 250, 400, 600 m), direction = (j % 12) * 30 degrees (0 = north, 6 = south).


def heights(higher: dict, base=100.0):
    """A pretend elevation tool: the spot and every ring point are at `base`, except ring points in `higher`."""
    def elevation(points):
        values = [base] + [base + higher.get(j, 0) for j in range(len(points) - 1)]
        return {"ok": True, "source": "test", "fetched_at": "x", "data": {"elevations_m": values}}
    return elevation


def walking(minutes_by_goal=None, default=1):
    """A pretend ORS: a straight path from start to goal, taking minutes_by_goal[goal] minutes."""
    def ask(profile, body):
        (lon1, lat1), (lon2, lat2) = body["coordinates"]
        minutes = (minutes_by_goal or {}).get((round(lat2, 6), round(lon2, 6)), default)
        return {"features": [{"properties": {"summary": {"duration": minutes * 60, "distance": 100}},
                              "geometry": {"type": "LineString", "coordinates": [[lon1, lat1], [lon2, lat2]]}}]}
    return ask


def overpass_with(*lines_latlon):
    """A pretend Overpass that knows these wadi lines (each a list of (lat, lon))."""
    def ask(query):
        return {"elements": [{"type": "way", "tags": {"waterway": "wadi"},
                              "geometry": [{"lat": a, "lon": b} for a, b in line]} for line in lines_latlon]}
    return ask


@pytest.fixture(autouse=True)
def no_wadis_and_simple_paths(monkeypatch):
    monkeypatch.setattr(exits, "_overpass", overpass_with())
    monkeypatch.setattr(exits, "_ask_ors", walking())


def test_ring_points_are_at_the_right_distances():
    ring = _ring_points(*SPOT)
    assert len(ring) == len(RADII_M) * 12 <= 49            # + the spot = at most 49: one elevation request
    to_m = exits._to_metres(SPOT[0])
    assert abs(math.dist(to_m(*SPOT), to_m(*ring[0])) - RADII_M[0]) < 2


def test_walking_time_is_never_shorter_than_the_hiking_rule(monkeypatch):
    monkeypatch.setattr(exits, "elevation", heights({0: 35}))          # 35 m up, 120 m north
    d = find_exit(*SPOT)["data"]
    assert d["walk_min"] == round(0.12 / 2.5 * 60 + 3.5) == 6          # not ORS's "1 min"
    assert d["slope_percent"] == 29 and d["steep"] is False


def test_picks_the_quickest_walk(monkeypatch):
    ring = _ring_points(*SPOT)
    monkeypatch.setattr(exits, "elevation", heights({12: 25, 13: 25, 29: 25}))   # three points 25 m higher
    monkeypatch.setattr(exits, "_ask_ors", walking({ring[12]: 19, ring[13]: 16, ring[29]: 22}))
    d = find_exit(*SPOT, min_climb_m=20)["data"]
    assert (d["exit_lat"], d["exit_lon"]) == ring[13] and d["walk_min"] == 16
    assert d["route_source"].startswith("walking path") and d["maps_link"].startswith("https://www.google.com/maps/search/?api=1&query=")


def test_never_sends_people_across_a_wadi(monkeypatch):
    ring = _ring_points(*SPOT)
    # Higher ground 250 m north (j=12) and 400 m south (j=30). A wadi runs east-west 60 m north of the spot.
    monkeypatch.setattr(exits, "elevation", heights({12: 40, 30: 40}))
    to_latlon = exits._from_metres(SPOT[0])
    x0, y0 = exits._to_metres(SPOT[0])(*SPOT)
    wadi = [to_latlon(x0 - 2000, y0 + 60), to_latlon(x0 + 2000, y0 + 60)]
    monkeypatch.setattr(exits, "_overpass", overpass_with(wadi))
    d = find_exit(*SPOT)["data"]
    assert (d["exit_lat"], d["exit_lon"]) == ring[30]                  # the south one, though it's farther
    assert d["candidates_across_wadi"] == 1 and d["wadi_crossing_check"] == "no mapped wadi crossed on the way"


def test_all_higher_ground_across_a_wadi_is_not_offered(monkeypatch):
    monkeypatch.setattr(exits, "elevation", heights({12: 40}))
    to_latlon = exits._from_metres(SPOT[0])
    x0, y0 = exits._to_metres(SPOT[0])(*SPOT)
    monkeypatch.setattr(exits, "_overpass", overpass_with([to_latlon(x0 - 2000, y0 + 60), to_latlon(x0 + 2000, y0 + 60)]))
    d = find_exit(*SPOT)["data"]
    assert d["found"] is False and "across a wadi" in d["note"]


def test_overpass_down_is_said_not_hidden(monkeypatch):
    monkeypatch.setattr(exits, "elevation", heights({0: 30}))
    def down(query):
        raise ToolError("all Overpass servers failed: test")
    monkeypatch.setattr(exits, "_overpass", down)
    d = find_exit(*SPOT)["data"]
    assert d["found"] is True and d["wadi_crossing_check"].startswith("not checked: Overpass was down")


def test_prefers_a_gentler_slope_over_a_cliff(monkeypatch):
    ring = _ring_points(*SPOT)
    monkeypatch.setattr(exits, "elevation", heights({0: 80, 24: 30}))   # 80 m up in 120 m (67 %) vs 30 m up in 400 m
    d = find_exit(*SPOT)["data"]
    assert (d["exit_lat"], d["exit_lon"]) == ring[24] and d["candidates_too_steep"] == 1


def test_a_path_that_does_not_reach_the_points_is_not_trusted(monkeypatch):
    monkeypatch.setattr(exits, "elevation", heights({0: 30}))
    def moved(profile, body):                                           # ORS moved both points 500 m onto a road
        return {"features": [{"properties": {"summary": {"duration": 60, "distance": 0}},
                              "geometry": {"type": "LineString", "coordinates": [[35.70, 31.45], [35.70, 31.45]]}}]}
    monkeypatch.setattr(exits, "_ask_ors", moved)
    assert find_exit(*SPOT)["data"]["route_source"].startswith("straight line")


def test_no_path_falls_back_to_a_straight_line(monkeypatch):
    monkeypatch.setattr(exits, "elevation", heights({j: 30 for j in range(48)}))
    def no_path(profile, body):
        raise ToolError("HTTP 404: no route")
    monkeypatch.setattr(exits, "_ask_ors", no_path)
    d = find_exit(*SPOT)["data"]
    assert d["route_source"].startswith("straight line") and d["distance_m"] == 120 and d["walk_min"] == 6


def test_flat_ground_is_an_answer_not_an_error(monkeypatch):
    monkeypatch.setattr(exits, "elevation", heights({}))
    r = find_exit(*SPOT)
    assert r["ok"] is True and r["data"]["found"] is False and "no ground" in r["data"]["note"]


def test_bad_input_or_heights_failing_give_ok_false(monkeypatch):
    assert find_exit(95, 35)["ok"] is False
    assert find_exit(*SPOT, min_climb_m=1)["ok"] is False
    monkeypatch.setattr(exits, "elevation", lambda points: {"ok": False, "error": "timeout after 10 s"})
    r = find_exit(*SPOT)
    assert r["ok"] is False and "timeout" in r["error"]


@pytest.mark.live
@pytest.mark.skipif(not config.get("ORS_API_KEY"), reason="ORS_API_KEY is empty in .env")
def test_real_exit_from_wadi_mujib(monkeypatch):
    monkeypatch.undo()                                                  # the real services, not the pretend ones
    r = find_exit(*SPOT)
    assert r["ok"] is True, r
    d = r["data"]
    if d["found"]:
        print(f"\n{d['climb_m']} m up, {d['distance_m']} m, {d['walk_min']} min, slope {d['slope_percent']}%, "
              f"steep={d['steep']} | {d['route_source']}\nwadi check: {d['wadi_crossing_check']} "
              f"(skipped {d['candidates_across_wadi']} across a wadi, {d['candidates_too_steep']} too steep)\n{d['maps_link']}")
    else:
        print("\nnot found:", d["note"])
