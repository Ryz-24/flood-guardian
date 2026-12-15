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


def test_a_full_run_calls_every_tool_once_in_a_sensible_order_and_waits_for_the_leader(world):
    r = run(TRIP)
    assert r["status"] == "awaiting_approval" and r["risk"]["level"] == 3
    titles = [e["title"] for e in r["events"]]
    assert titles[0] == "plan" and titles[-1] == "waiting for the leader"
    results = [e["title"] for e in r["events"] if e["kind"] == "tool_result"]
    tools = ["geocode:destination", "geocode:start", "road_routes", "road_crossings:r1", "road_crossings:r2",
             "waterways_near", "upstream_basin", "rain_forecast", "rain_ensemble", "official_warnings", "find_exit"]
    assert sorted(results) == sorted(tools)                               # each one answered, once
    first = {t: titles.index(t) for t in tools + ["AI risk assessment", "trip risk"]}
    for before, after in [("geocode:destination", "geocode:start"), ("geocode:start", "road_routes"),
                          ("road_routes", "road_crossings:r1"), ("upstream_basin", "rain_forecast"),
                          ("rain_forecast", "rain_ensemble")]:
        assert first[before] < first[after], (before, after)               # what a step needs comes first
    assert max(len(titles) - 1 - titles[::-1].index(t) for t in tools) < first["AI risk assessment"] < first["trip risk"]


def test_sources_are_asked_at_the_same_time_but_never_more_than_2_map_requests(world, monkeypatch):
    import threading
    import time as clock
    busy = {"all": 0, "all_max": 0, "map": 0, "map_max": 0}
    lock = threading.Lock()

    def slow(name, answer, uses_map):
        def tool(*args, **kwargs):
            with lock:
                busy["all"] += 1
                busy["all_max"] = max(busy["all_max"], busy["all"])
                if uses_map:
                    busy["map"] += 1
                    busy["map_max"] = max(busy["map_max"], busy["map"])
            clock.sleep(0.15)
            with lock:
                busy["all"] -= 1
                busy["map"] -= uses_map
            return answer
        monkeypatch.setattr(loop, name, tool)

    for name in ("road_crossings", "waterways_near", "find_exit"):
        slow(name, getattr(loop, name)(), True)                            # the pretend answers from `world`
    for name in ("official_warnings", "upstream_basin"):
        slow(name, getattr(loop, name)(), False)
    run(TRIP)
    assert busy["all_max"] >= 3 and busy["map_max"] == 2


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


# --- the automatic AI retry (Google busy) --------------------------------------------------------------

BUSY = {"level": 0, "cause": "ai_busy", "reasons": ["TEST busy"], "reasons_en": ["TEST busy"], "numbers": {}, "problem": "HTTP 503"}
ANSWER = {"level": 2, "reasons": ["TEST سبب"], "reasons_en": ["TEST reason"], "numbers": {}}


@pytest.fixture
def busy_run(world, monkeypatch):
    monkeypatch.setattr(assessment, "decide_risk", lambda trip, results: dict(BUSY))
    r = run(TRIP)
    return r


def later(run, minutes):
    return datetime.fromisoformat(run["auto_retry"]["next_at"]) + timedelta(minutes=minutes)


def test_a_busy_ai_keeps_the_evidence_and_plans_an_automatic_retry(busy_run):
    assert busy_run["status"] == "awaiting_approval" and busy_run["auto_retry"]["active"] is True
    assert "rain_forecast" in busy_run["evidence"] and "line" not in str(busy_run["evidence"]["road_routes"])
    assert "automatic retry" in [e["title"] for e in busy_run["events"]]


def test_the_retry_waits_for_its_time_then_takes_the_ai_answer_without_running_tools(busy_run, world, monkeypatch):
    monkeypatch.setattr(loop, "decide_risk", lambda trip, evidence: dict(ANSWER))
    tools_before = len(world)
    assert loop.retry_assessment(busy_run["run_id"], later(busy_run, -1)) is None      # not yet
    r = loop.retry_assessment(busy_run["run_id"], later(busy_run, 0))
    assert r["risk"]["level"] == 2 and r["status"] == "awaiting_approval" and "evidence" not in r
    assert [o["id"] for o in r["proposal"]["options"]][0] == "delay"                  # level-2 choices now
    assert r["auto_retry"]["active"] is False and len(world) == tools_before          # no tool asked again


def test_still_busy_tries_again_until_five_times_then_stops(busy_run, monkeypatch):
    monkeypatch.setattr(loop, "decide_risk", lambda trip, evidence: dict(BUSY))
    r = busy_run
    for _ in range(5):
        r = loop.retry_assessment(r["run_id"], later(r, 0))
    assert r["auto_retry"] == {"active": False, "tries": 5, "max": 5, "every_min": 2, "next_at": None}
    assert "stopped" in [e for e in r["events"] if e["kind"] == "risk"][-1]["detail_en"]
    assert loop.retry_assessment(r["run_id"], later(busy_run, 60)) is None


def test_no_retry_after_the_leader_decided(busy_run, monkeypatch):
    monkeypatch.setattr(loop, "decide_risk", lambda trip, evidence: dict(ANSWER))
    db.set_status(busy_run["run_id"], "done")
    assert loop.retry_assessment(busy_run["run_id"], later(busy_run, 0)) is None


def test_missing_sources_are_not_retried_automatically(world, monkeypatch):
    monkeypatch.setattr(assessment, "decide_risk", lambda trip, results: dict(BUSY, cause="missing_sources"))
    r = run(TRIP)
    assert "auto_retry" not in r and "evidence" not in r



def test_no_trip_length_needed_arrival_is_departure_plus_driving_and_the_window_ends_5_h_later(world):
    trip = {k: v for k, v in TRIP.items() if k != "duration_h"}
    r = run(trip)
    departure = datetime.fromisoformat(TOMORROW_9)
    assert r["window"]["arrival"] == (departure + timedelta(minutes=67)).isoformat(timespec="minutes")   # road r1: 67 min
    assert r["window"]["end"] == (departure + timedelta(minutes=67, hours=5)).isoformat(timespec="minutes")
    assert "time window" in [e["title"] for e in r["events"]]


def test_without_a_start_point_the_group_is_at_the_wadi_from_departure(world):
    trip = {k: v for k, v in TRIP.items() if k not in ("duration_h", "start_point")}
    r = run(trip)
    assert r["window"]["arrival"] == datetime.fromisoformat(TOMORROW_9).isoformat(timespec="minutes")


# --- the plan follows the trip (TEST data) ---------------------------------------

def test_the_plan_and_its_reasons_follow_the_trip():
    from app.agent.loop import _plan, _plan_choices
    near = _plan({}, has_start=True, is_past=False, ensemble=True)
    far = _plan({}, has_start=False, is_past=False, ensemble=False)
    tools = lambda plan: [s["tool"] for s in plan]
    assert "road_routes" in tools(near) and "rain_ensemble" in tools(near)
    assert "road_routes" not in tools(far) and "rain_ensemble" not in tools(far)
    en = [c[1] for c in _plan_choices({}, has_start=False, is_past=False, ensemble=False)]
    assert any("No start point" in c for c in en) and any("more than 7 days" in c for c in en)
    en = [c[1] for c in _plan_choices({"destination_point": [31.4, 35.6]}, has_start=True, is_past=True, ensemble=False)]
    assert any("pinned" in c for c in en) and any("really fell" in c for c in en)
