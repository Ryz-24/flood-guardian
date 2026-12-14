"""Tests for the agent loop. Offline: every tool and the AI are pretend versions (inside the tests only),
and each test has its own empty database. Live: one real run, Amman → Wadi Mujib, tomorrow morning."""
from datetime import datetime, timedelta

import pytest

from app import config, db
from app.agent import assessment, loop
from app.tools.common import AMMAN

TOMORROW_9 = (datetime.now(AMMAN) + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0).isoformat()
TRIP = {"goal": "TEST رحلة مدرسية", "destination": "Wadi Mujib", "start_point": "Amman", "departure": TOMORROW_9,
        "duration_h": 5, "group_size": 18, "group_type": "school", "leader_email": "leader@example.com"}
LINE = {"type": "LineString", "coordinates": [[35.91, 31.95], [35.57, 31.47]]}


def ok(data):
    return {"ok": True, "source": "test", "fetched_at": "x", "data": data}


def failed(error):
    return {"ok": False, "source": "test", "fetched_at": "x", "error": error}


@pytest.fixture
def world(monkeypatch, tmp_path):
    """An empty database plus pretend tools that remember how they were called."""
    monkeypatch.setattr(db, "_engine", None)
    db.connect(f"sqlite:///{tmp_path / 'test.db'}")
    calls = []

    def fake(name, answer):
        def tool(*args, **kwargs):
            calls.append((name, args))
            return answer(*args) if callable(answer) else answer
        monkeypatch.setattr(loop, name, tool)

    places = {"Wadi Mujib": (31.44513, 35.70185), "Amman": (31.9539, 35.9106)}
    fake("geocode", lambda p: ok({"lat": places[p][0], "lon": places[p][1], "name": p}))
    fake("road_routes", ok({"count": 2, "routes": [{"id": "r1", "duration_min": 67, "distance_km": 83.3, "line": LINE},
                                                   {"id": "r2", "duration_min": 91, "distance_km": 91.4, "line": LINE}]}))
    fake("road_crossings", ok({"count": 1, "crossings": [{"lat": 31.47, "lon": 35.57, "kind": "bridge",
                                                          "waterway_name": "وادي الموجب", "km_from_start": 80.1}]}))
    fake("waterways_near", ok({"any_in_wadi": True, "points": [{"in_wadi": True}]}))
    fake("upstream_basin", ok({"area_km2": 4530.3, "sample_points": [[31.3, 35.9], [31.2, 36.1]],
                               "outline": {"type": "Polygon", "coordinates": [[[35.6, 31.4], [36.5, 31.4], [36.5, 30.7], [35.6, 31.4]]]}}))
    fake("rain_forecast", ok({"max_3h_mm": 12.8, "total_mm": 17.9}))
    fake("rain_history", ok({"max_3h_mm": 12.8, "total_mm": 17.95}))
    fake("rain_ensemble", ok({"share_above": 0.3, "threshold_3h_mm": 10.0}))
    fake("official_warnings", ok({"count": 1, "warnings": []}))
    fake("find_exit", ok({"found": True, "exit_lat": 31.4446, "exit_lon": 35.7008, "climb_m": 18.0, "walk_min": 5,
                          "route": LINE, "route_source": "test", "maps_link": "https://www.google.com/maps/dir/?api=1"}))
    monkeypatch.setattr(assessment, "decide_risk",
                        lambda trip, results: {"level": 3, "reasons": ["سبب تجريبي"], "numbers": {}, "_seen": sorted(results)})
    return calls


def run(trip):
    trip_id = db.create_trip(trip)
    run_id = loop.start_run(trip_id)
    assert db.get_run(run_id)["status"] == "understanding"      # created straight away, before any work
    return loop.run_agent(run_id)


def test_a_full_run_calls_every_tool_in_order_and_waits_for_the_leader(world):
    r = run(TRIP)
    assert r["status"] == "awaiting_approval" and r["risk"]["level"] == 3
    titles = [e["title"] for e in r["events"]]
    assert titles[0] == "plan" and titles[-1] == "waiting for the leader"
    order = ["geocode:destination", "geocode:start", "road_routes", "road_crossings:r1", "road_crossings:r2",
             "waterways_near", "upstream_basin", "rain_forecast", "rain_ensemble", "official_warnings", "find_exit",
             "AI risk assessment", "trip risk"]
    seen = [t for t in titles if t in order]
    steps = [t for i, t in enumerate(seen) if i == 0 or t != seen[i - 1]]     # call + result count as one step
    assert steps == order
    assert all("ms" in e for e in r["events"] if e["kind"] == "tool_result" and e.get("tool") != "map")
    rain_call = next(args for name, args in world if name == "rain_forecast")
    assert rain_call[0] == [(31.3, 35.9), (31.2, 36.1)]           # rain is checked over the whole basin


def test_plan_and_timeline_have_english_copies_for_the_english_page(world):
    r = run(TRIP)
    assert all(step["why"] and step["why_en"] for step in r["plan"])
    written = [e for e in r["events"] if e.get("detail")]
    assert written and all(e.get("detail_en") for e in written)
    assert not any("safe" in e["detail_en"].lower() for e in written)


def test_the_map_is_all_geojson_for_the_web_page(world):
    m = run(TRIP)["map"]
    assert m["route"]["type"] == "Feature" and m["route"]["properties"]["id"] == "r1"
    assert len(m["alt_routes"]["features"]) == 1
    assert len(m["wadi_segments"]["features"]) == 2               # one crossing on each route
    assert m["basins"]["geometry"]["type"] == "Polygon" and len(m["exits"]["features"]) == 2
    assert {f["properties"]["role"] for f in m["places"]["features"]} == {"destination", "start"}


def test_a_past_day_is_a_replay_with_real_rain(world):
    r = run(TRIP | {"departure": "2018-10-25T09:00:00+03:00"})
    names = [n for n, _ in world]
    assert "rain_history" in names and "rain_forecast" not in names and "rain_ensemble" not in names
    assert any(step["tool"] == "rain_history" for step in r["plan"])


def test_far_ahead_skips_the_ensemble_and_says_so(world):
    later = (datetime.now(AMMAN) + timedelta(days=10)).isoformat()
    r = run(TRIP | {"departure": later})
    assert "rain_ensemble" not in [n for n, _ in world]
    assert any(e["title"] == "rain_ensemble" and "لم يُفحص" in e["detail"] for e in r["events"])


def test_no_start_point_means_no_routes(world):
    r = run({k: v for k, v in TRIP.items() if k != "start_point"})
    assert "road_routes" not in [n for n, _ in world] and r["map"]["route"]["features"] == []


def test_a_place_clicked_on_the_map_needs_no_lookup(world):
    run({k: v for k, v in TRIP.items() if k != "start_point"} | {"destination_point": [31.45, 35.70]})
    assert "geocode" not in [n for n, _ in world]


def test_missing_trip_details_give_level_zero_without_calling_tools(world):
    r = run({"goal": "TEST", "leader_email": "leader@example.com"})          # no departure
    assert r["risk"]["level"] == 0 and world == [] and r["status"] == "awaiting_approval"


def test_a_failing_tool_is_recorded_and_the_run_goes_on(world, monkeypatch):
    monkeypatch.setattr(loop, "upstream_basin", lambda *a, **k: failed("basin file missing"))
    r = run(TRIP)
    assert r["status"] == "awaiting_approval"
    assert any(e["title"] == "upstream_basin" and "basin file missing" in e["detail"] for e in r["events"])
    rain_call = next(args for name, args in world if name == "rain_forecast")
    assert rain_call[0] == [(31.44513, 35.70185)]                 # falls back to the destination itself


def test_a_bug_ends_as_error_and_is_logged(world, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("TEST bug")
    monkeypatch.setattr(loop, "find_exit", broken)
    r = run(TRIP)
    assert r["status"] == "error" and r["events"][-1]["kind"] == "error" and "TEST bug" in r["events"][-1]["detail"]


@pytest.mark.live
@pytest.mark.skipif(not (config.get("GEMINI_API_KEY") and config.get("ORS_API_KEY")), reason="needs Gemini and ORS keys")
def test_real_run_amman_to_wadi_mujib(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_engine", None)
    db.connect(f"sqlite:///{tmp_path / 'live.db'}")
    r = run(TRIP | {"goal": "TEST school trip to Wadi Mujib"})
    print(f"\nstatus: {r['status']} | level {r['risk']['level']} | AI problem: {r['risk'].get('problem')}")
    for e in r["events"]:
        print(f"  {e['seq']:>2} {e['kind']:<11} {e['title']:<22} {e.get('ms', ''):>6}  {e['detail'][:110]}")
    assert r["status"] == "awaiting_approval"
