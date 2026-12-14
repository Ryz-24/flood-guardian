"""The trip monitor (app/agent/monitor.py) and the part 2 routes, without internet.

Pretend tools, pretend emails and a pretend clock live only here, in the tests.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import db, main
from app.agent import monitor
from app.tools.common import AMMAN

NOW = datetime(2026, 12, 20, 6, 0, tzinfo=AMMAN)
DEPARTURE = datetime(2026, 12, 23, 9, 0, tzinfo=AMMAN)        # 75 hours after NOW
DEST = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [35.57, 31.47]},
        "properties": {"role": "destination", "name": "Wadi Mujib"}}
EXIT = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [35.571, 31.471]},
        "properties": {"climb_m": 18, "maps_link": "https://www.google.com/maps?q=31.471,35.571"}}


def ok(data):
    return {"ok": True, "source": "test", "fetched_at": "x", "data": data}


def warning(url, covers=True, rain=True):
    return {"title": f"TEST warning {url}", "area_text": "TEST", "cap_url": url, "covers_points": covers,
            "mentions_rain": rain, "mentions_flood": False}


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "_engine", None)
    db.connect(f"sqlite:///{tmp_path / 'test.db'}")
    state = {"now": NOW, "rain": 2.0, "warnings": [], "mails": [], "calls": [], "demo": False}
    monkeypatch.setattr(monitor, "real_now", lambda: state["now"])
    monkeypatch.setattr(monitor, "demo", lambda: state["demo"])
    monkeypatch.setattr(monitor, "upstream_basin",
                        lambda lat, lon, samples: ok({"sample_points": [[31.3, 35.9], [31.2, 36.1]]}))

    def rain(points, start, end):
        state["calls"].append(("rain", points, start, end))
        return state["rain"] if isinstance(state["rain"], dict) else ok({"max_3h_mm": state["rain"], "total_mm": state["rain"]})

    def warnings(points, start, end):
        state["calls"].append(("warnings", points, start, end))
        return ok({"warnings": list(state["warnings"])})

    monkeypatch.setattr(monitor, "rain_forecast", rain)
    monkeypatch.setattr(monitor, "official_warnings", warnings)
    monkeypatch.setattr(monitor, "send_email", lambda to, subject, html: state["mails"].append((to, subject, html))
                        or {"ok": True, "source": "test", "data": {}})
    return state


def scheduled_run(departure=DEPARTURE, backup="backup@example.com"):
    trip = {"goal": "TEST trip", "destination": "Wadi Mujib", "departure": departure.isoformat(), "duration_h": 5,
            "leader_email": "leader@example.com", "backup_email": backup}
    trip_id = db.create_trip(trip)
    return db.save_run({"status": "scheduled", "trip": trip | {"trip_id": trip_id},
                        "risk": {"level": 1, "reasons": ["TEST"], "numbers": {}},
                        "map": {"places": {"type": "FeatureCollection", "features": [DEST]},
                                "exits": {"type": "FeatureCollection", "features": [EXIT]}}}, trip_id)


def titles(run_id):
    return [e["title"] for e in db.get_run(run_id)["events"]]


def at(world, run_id, when):
    world["now"] = when
    monitor.step(run_id)
    return db.get_run(run_id)


# --- the schedule ---------------------------------------------------------------------------------

def test_first_step_starts_watching_with_a_baseline_check_and_no_alert(world):
    run_id = scheduled_run()
    run = at(world, run_id, NOW)
    assert titles(run_id)[:2] == ["monitoring started", "baseline check"]
    assert run["monitor"]["baseline"] == {"max_3h_mm": 2.0} and not world["mails"]
    rain_points = world["calls"][0][1]
    assert rain_points == [(31.3, 35.9), (31.2, 36.1)]             # rain over the whole basin


def test_before_the_precheck_there_is_one_check_a_day(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    at(world, run_id, NOW + timedelta(hours=5))
    assert titles(run_id).count("baseline check") == 1 and "monitoring check" not in titles(run_id)
    at(world, run_id, NOW + timedelta(hours=23))                    # 2 h before the pre-departure check
    assert "monitoring check" not in titles(run_id)


def test_pre_departure_check_is_emailed_with_three_buttons(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    run = at(world, run_id, DEPARTURE - timedelta(hours=3))
    assert run["monitor"]["precheck"]["sent_at"] and "pre-departure check" in titles(run_id)
    to, subject, html = world["mails"][-1]
    assert to == ["leader@example.com"] and "فحص ما قبل الانطلاق" in subject
    assert all(f"/{c}\"" in html for c in ("go", "delay", "cancel"))
    at(world, run_id, DEPARTURE - timedelta(hours=2))
    assert titles(run_id).count("pre-departure check") == 1         # only once


def test_no_precheck_when_the_decision_was_close_to_departure(world):
    run_id = scheduled_run(departure=NOW + timedelta(hours=2))
    run = at(world, run_id, NOW)
    run = at(world, run_id, NOW + timedelta(minutes=10))
    assert run["monitor"]["precheck"]["skipped"] and not world["mails"]


def test_departure_starts_monitoring_every_30_minutes_and_the_end_stops_it(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    run = at(world, run_id, DEPARTURE)
    assert run["status"] == "monitoring" and "trip started" in titles(run_id)
    checks = lambda: titles(run_id).count("monitoring check")
    first = checks()
    at(world, run_id, DEPARTURE + timedelta(minutes=10))
    assert checks() == first
    at(world, run_id, DEPARTURE + timedelta(minutes=31))
    assert checks() == first + 1
    run = at(world, run_id, DEPARTURE + timedelta(hours=5))
    assert run["status"] == "done" and titles(run_id)[-1] == "monitoring ended"


def test_a_past_trip_ends_at_once(world):
    run_id = scheduled_run(departure=NOW - timedelta(days=3))
    run = at(world, run_id, NOW)
    assert run["status"] == "done" and not world["calls"]


# --- what counts as worse ------------------------------------------------------------------------------

def test_a_new_official_warning_covering_the_trip_alerts_the_leader(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    world["warnings"] = [warning("https://jmd/1")]
    run = at(world, run_id, NOW + timedelta(hours=24))
    to, subject, html = world["mails"][-1]
    assert to == ["leader@example.com"] and "/ack/" in html and "google.com/maps" in html
    assert run["monitor"]["alerts"][0]["sent"] is True and "alert sent" in titles(run_id)
    at(world, run_id, NOW + timedelta(hours=48))                    # the same warning again: no second alert
    assert len(db.get_run(run_id)["monitor"]["alerts"]) == 1


def test_warnings_that_do_not_cover_the_trip_or_are_not_about_rain_are_not_alerts(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    world["warnings"] = [warning("https://jmd/2", covers=False), warning("https://jmd/3", rain=False)]
    run = at(world, run_id, NOW + timedelta(hours=24))
    assert not run["monitor"]["alerts"]


@pytest.mark.parametrize("new_rain, alerted", [(6.9, False), (7.0, True)])
def test_rain_must_go_up_by_5_mm_to_alert(world, new_rain, alerted):
    run_id = scheduled_run()
    at(world, run_id, NOW)                                          # baseline 2.0 mm
    world["rain"] = new_rain
    run = at(world, run_id, NOW + timedelta(hours=24))
    assert bool(run["monitor"]["alerts"]) is alerted


def test_a_failing_tool_is_logged_and_is_not_an_alert(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    world["rain"] = {"ok": False, "source": "test", "error": "timeout after 10 s"}
    run = at(world, run_id, NOW + timedelta(hours=24))
    last = [e for e in run["events"] if e["title"] == "monitoring check"][-1]
    assert last["ok"] is False and "timeout" in last["detail_en"] and not run["monitor"]["alerts"]


# --- escalation -------------------------------------------------------------------------------------

def test_no_received_after_5_minutes_goes_to_the_backup_once(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    world["warnings"] = [warning("https://jmd/1")]
    at(world, run_id, NOW + timedelta(hours=24))
    alert_time = world["now"]
    at(world, run_id, alert_time + timedelta(minutes=4))
    assert len(world["mails"]) == 1
    at(world, run_id, alert_time + timedelta(minutes=5))
    assert world["mails"][-1][0] == ["backup@example.com"] and "escalation" in titles(run_id)
    at(world, run_id, alert_time + timedelta(minutes=9))
    assert len(world["mails"]) == 2


def test_received_stops_the_escalation(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    world["warnings"] = [warning("https://jmd/1")]
    at(world, run_id, NOW + timedelta(hours=24))
    assert monitor.acknowledge(run_id, 1, "page")["acked_at"]
    at(world, run_id, world["now"] + timedelta(minutes=10))
    assert len(world["mails"]) == 1 and "alert received" in titles(run_id)


def test_without_a_backup_contact_the_timeline_says_so(world):
    run_id = scheduled_run(backup=None)
    at(world, run_id, NOW)
    world["warnings"] = [warning("https://jmd/1")]
    at(world, run_id, NOW + timedelta(hours=24))
    run = at(world, run_id, world["now"] + timedelta(minutes=6))
    assert len(world["mails"]) == 1 and run["monitor"]["alerts"][0]["escalated_to_backup"] is False


# --- the demo clock ---------------------------------------------------------------------------------

def test_demo_clock_tells_the_whole_story_in_minutes(world):
    world["demo"] = True
    run_id = scheduled_run()
    run = at(world, run_id, NOW)
    assert run["monitor"]["clock"]["speed"] == 30
    assert monitor.trip_now(run["monitor"], NOW) == DEPARTURE - timedelta(hours=3, minutes=10)
    run = at(world, run_id, NOW + timedelta(seconds=20))              # 10 trip minutes later
    assert run["monitor"]["precheck"]["sent_at"]
    run = at(world, run_id, NOW + timedelta(minutes=6, seconds=20))   # 3 h 10 min of trip time
    assert run["status"] == "monitoring"
    run = at(world, run_id, NOW + timedelta(minutes=17))              # departure + 5 h
    assert run["status"] == "done"


# --- answers ------------------------------------------------------------------------------------------

def precheck_sent(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    at(world, run_id, DEPARTURE - timedelta(hours=3))
    return run_id


def test_worse_news_at_the_precheck_is_an_alert_with_a_received_button(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    world["warnings"] = [warning("https://jmd/9")]
    run = at(world, run_id, DEPARTURE - timedelta(hours=3))
    html = world["mails"][-1][2]
    assert "/ack/" in html and "/precheck/" in html and len(world["mails"]) == 1     # one email, both buttons
    assert run["monitor"]["alerts"][0]["sent"] is True
    at(world, run_id, world["now"] + timedelta(minutes=6))
    assert world["mails"][-1][0] == ["backup@example.com"]


def test_precheck_go_keeps_watching_and_a_second_answer_is_refused(world):
    run_id = precheck_sent(world)
    assert monitor.answer_precheck(run_id, "go", "email")["ok"]
    assert db.get_run(run_id)["status"] == "scheduled"
    assert not monitor.answer_precheck(run_id, "cancel", "email")["ok"]


def test_precheck_cancel_ends_the_trip_and_records_the_decision(world):
    run_id = precheck_sent(world)
    monitor.answer_precheck(run_id, "cancel", "email")
    assert db.get_run(run_id)["status"] == "done" and db.last_decision(run_id)["option_id"] == "cancel"


def test_precheck_delay_asks_for_the_new_time_on_the_run_page(world):
    run_id = precheck_sent(world)
    monitor.answer_precheck(run_id, "delay", "email")
    run = db.get_run(run_id)
    assert run["status"] == "awaiting_approval"
    assert [o["id"] for o in run["proposal"]["options"]] == ["delay", "cancel"]


def test_test_warning_alerts_and_is_labelled_everywhere(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    monitor.add_test_warning(run_id, "flood expected in Wadi Mujib")
    world["now"] = NOW + timedelta(minutes=1)
    monitor.step(run_id, check_now=True)
    to, subject, html = world["mails"][-1]
    assert subject.startswith("[TEST INPUT]") and "TEST INPUT" in html
    run = db.get_run(run_id)
    assert run["monitor"]["alerts"][0]["test"] is True
    assert any("[TEST INPUT]" in e["detail_en"] for e in run["events"] if e["title"] == "TEST INPUT warning")


def test_the_location_is_checked_too(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    monitor.set_location(run_id, 31.5, 35.6, "manual")
    world["now"] = NOW + timedelta(minutes=1)
    monitor.step(run_id, check_now=True)
    warning_points = [c[1] for c in world["calls"] if c[0] == "warnings"][-1]
    assert warning_points == [(31.47, 35.57), (31.5, 35.6)]


def test_a_crash_in_one_run_is_logged_and_the_others_still_run(world, monkeypatch):
    broken, fine = scheduled_run(), scheduled_run()
    real_step = monitor.step

    def step(run_id, check_now=False):
        if run_id == broken:
            raise RuntimeError("TEST bug")
        real_step(run_id, check_now)

    monkeypatch.setattr(monitor, "step", step)
    monitor.tick()
    assert "monitor error" in titles(broken) and "baseline check" in titles(fine)


# --- the routes -------------------------------------------------------------------------------------

@pytest.fixture
def client(world):
    return TestClient(main.app)


def test_location_and_test_warning_routes_need_a_watched_run(client, world):
    run_id = scheduled_run()
    assert client.post(f"/api/runs/{run_id}/location", json={"lat": 31.5, "lon": 35.6, "source": "gps"}).status_code == 409
    at(world, run_id, NOW)                                          # monitoring has started
    assert client.post(f"/api/runs/{run_id}/location", json={"lat": 31.5, "lon": 35.6, "source": "gps"}).status_code == 200
    assert client.post(f"/api/runs/{run_id}/location", json={"lat": 91, "lon": 35.6, "source": "gps"}).status_code == 422
    assert client.post(f"/api/runs/{run_id}/test-warning", json={"text": "TEST flood"}).status_code == 403   # real trip
    world["demo"] = True
    demo_run = scheduled_run()
    at(world, demo_run, NOW)
    assert client.post(f"/api/runs/{demo_run}/test-warning", json={"text": "TEST flood"}).status_code == 200
    assert db.get_run(demo_run)["monitor"]["alerts"][0]["test"] is True     # the check ran straight away


def test_email_links_only_open_a_page_and_the_button_does_the_change(client, world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    world["warnings"] = [warning("https://jmd/1")]
    at(world, run_id, NOW + timedelta(hours=24))
    link = world["mails"][-1][2].split("/ack/")[1].split('"')[0]
    page = client.get(f"/ack/{link}")
    assert page.status_code == 200 and "<form" in page.text
    assert db.get_run(run_id)["monitor"]["alerts"][0]["acked_at"] is None      # opening is not answering
    assert "تم الاستلام" in client.post(f"/ack/{link}").text
    assert db.get_run(run_id)["monitor"]["alerts"][0]["acked_by"] == "email"
    assert "غير صالح" in client.post("/ack/not-a-real-token").text


def test_precheck_buttons_from_the_email(client, world):
    run_id = precheck_sent(world)
    token = world["mails"][-1][2].split("/precheck/")[1].split("/")[0]
    assert "<form" in client.get(f"/precheck/{token}/go").text
    assert db.get_run(run_id)["monitor"]["precheck"]["answer"] is None
    client.post(f"/precheck/{token}/cancel")
    assert db.get_run(run_id)["status"] == "done"
    assert client.get(f"/precheck/{token}/explode").status_code == 422


def test_precheck_and_received_from_the_run_page(client, world):
    run_id = precheck_sent(world)
    assert client.post(f"/api/runs/{run_id}/precheck", json={"choice": "go"}).json()["then"] == "go"
    assert client.post(f"/api/runs/{run_id}/precheck", json={"choice": "cancel"}).status_code == 409
    assert client.post(f"/api/runs/{run_id}/alerts/1/ack").status_code == 404


def test_no_link_secrets_in_the_run_object(client, world):
    run_id = precheck_sent(world)
    token = world["mails"][-1][2].split("/precheck/")[1].split("/")[0]
    assert token not in client.get(f"/api/runs/{run_id}").text


# --- the end of the trip -----------------------------------------------------------------------------

def test_trip_over_stops_checks_and_escalation(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    world["warnings"] = [warning("https://jmd/1")]
    at(world, run_id, NOW + timedelta(hours=24))                    # an alert waits for "received"
    assert monitor.end_trip(run_id, "page")["ok"]
    run = at(world, run_id, world["now"] + timedelta(minutes=10))
    assert run["status"] == "done" and run["monitor"]["ended"]["via"] == "page"
    assert len(world["mails"]) == 1                                  # no escalation after the end
    assert not monitor.end_trip(run_id, "page")["ok"]                # only once


def test_trip_over_from_the_email_link_and_the_page(client, world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    world["warnings"] = [warning("https://jmd/1")]
    at(world, run_id, NOW + timedelta(hours=24))
    html = world["mails"][-1][2]
    token = html.split("/end/")[1].split('"')[0]
    assert "<form" in client.get(f"/end/{token}").text and db.get_run(run_id)["status"] == "scheduled"
    assert "انتهت الرحلة" in client.post(f"/end/{token}").text
    assert db.get_run(run_id)["status"] == "done"
    assert client.post(f"/api/runs/{run_id}/end-trip").status_code == 409          # already over


def test_trip_over_button_on_the_page(client, world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    assert client.post(f"/api/runs/{run_id}/end-trip").json()["ok"] is True
    assert db.get_run(run_id)["status"] == "done"


def test_a_location_is_checked_at_once_only_when_new_or_500_m_away(world):
    run_id = scheduled_run()
    at(world, run_id, NOW)
    assert monitor.set_location(run_id, 31.5, 35.6, "gps") is True                  # the first one
    assert monitor.set_location(run_id, 31.501, 35.601, "gps") is False             # ~140 m: just saved
    assert db.get_run(run_id)["monitor"]["location"]["lat"] == 31.501
    assert monitor.set_location(run_id, 31.51, 35.6, "gps") is True                 # ~1.1 km: news
    assert titles(run_id).count("location") == 2


# --- when watching ends without a trip length ------------------------------------------------------------

def run_with_window(end_hours_after_departure=10):
    """A scheduled run whose agent worked out the window (arrival + 5 h): no duration_h at all."""
    run_id = scheduled_run()
    run = db.get_run(run_id)
    run["trip"].pop("duration_h", None)
    window = {"start": DEPARTURE.isoformat(), "arrival": (DEPARTURE + timedelta(hours=2)).isoformat(),
              "end": (DEPARTURE + timedelta(hours=end_hours_after_departure)).isoformat()}
    db.save_run({k: v for k, v in run.items() if k not in ("events", "trip_id", "kind")} | {"window": window},
                run["trip_id"], run["kind"])
    return run_id


def test_watching_ends_at_the_window_end_and_tells_the_leader(world):
    run_id = run_with_window(10)
    at(world, run_id, NOW)
    assert at(world, run_id, DEPARTURE + timedelta(hours=9, minutes=59))["status"] == "monitoring"
    run = at(world, run_id, DEPARTURE + timedelta(hours=10))
    assert run["status"] == "done" and run["monitor"]["ended"]["via"] == "time_limit"
    assert "توقفت متابعة" in world["mails"][-1][1]


def test_keep_watching_restarts_for_3_more_hours(world):
    run_id = run_with_window(10)
    at(world, run_id, NOW)
    at(world, run_id, DEPARTURE + timedelta(hours=10))
    assert monitor.keep_watching(run_id)["ok"]
    run = db.get_run(run_id)
    assert run["status"] == "monitoring" and monitor.window(run)[1] == DEPARTURE + timedelta(hours=13)
    assert at(world, run_id, DEPARTURE + timedelta(hours=12))["status"] == "monitoring"


def test_keep_watching_is_refused_after_the_leader_ended_the_trip(world):
    run_id = run_with_window(10)
    at(world, run_id, NOW)
    monitor.end_trip(run_id, "page")
    assert not monitor.keep_watching(run_id)["ok"]


def test_reaching_the_wadi_continues_and_leaving_it_ends_watching(world):
    run_id = run_with_window(10)
    at(world, run_id, NOW)
    at(world, run_id, DEPARTURE + timedelta(hours=2))
    monitor.set_location(run_id, 31.475, 35.572, "gps")                     # ~600 m from the destination
    run = db.get_run(run_id)
    assert run["monitor"]["reached_at"] and run["status"] == "monitoring"
    monitor.set_location(run_id, 31.50, 35.60, "gps")                       # ~4 km away
    run = db.get_run(run_id)
    assert run["status"] == "done" and run["monitor"]["ended"]["via"] == "location"


def test_being_far_away_before_arriving_does_not_end_anything(world):
    run_id = run_with_window(10)
    at(world, run_id, NOW)
    monitor.set_location(run_id, 31.95, 35.91, "gps")                       # still in Amman
    assert db.get_run(run_id)["status"] == "scheduled"


def test_keep_watching_route(client, world):
    run_id = run_with_window(10)
    assert client.post(f"/api/runs/{run_id}/keep-watching").status_code == 409             # still watched
    at(world, run_id, NOW)
    at(world, run_id, DEPARTURE + timedelta(hours=10))
    assert client.post(f"/api/runs/{run_id}/keep-watching").json()["ok"] is True
