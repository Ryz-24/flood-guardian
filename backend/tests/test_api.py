"""Tests for the web API. The agent, the PDF and the email are pretend versions (inside the tests only),
and each test has its own empty database. Nothing leaves the computer."""
import json

import pytest
from fastapi.testclient import TestClient

from app import db, main
from app.agent import act

TRIP = {"goal": "TEST رحلة مدرسية", "destination": "Wadi Mujib", "departure": "2026-12-17T09:00:00+03:00",
        "group_size": 18, "group_type": "school", "leader_email": "leader@example.com", "backup_email": "backup@example.com"}
OPTIONS = [{"id": "delay", "label": "تأجيل الرحلة", "why": "x", "level": None, "extra_min": 0},
           {"id": "change_route", "label": "اختيار طريق بديل", "why": "x", "level": None, "extra_min": 0},
           {"id": "cancel", "label": "إلغاء الرحلة", "why": "x", "level": None, "extra_min": 0}]
ROUTE = {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[35.9, 31.9], [35.6, 31.4]]},
         "properties": {"id": "r1"}}
ALT = {"type": "FeatureCollection", "features": [ROUTE | {"properties": {"id": "r2"}}]}


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "_engine", None)
    db.connect(f"sqlite:///{tmp_path / 'test.db'}")
    main._recent_trips.clear()

    def fake_agent(run_id):                     # what the real agent leaves behind: a run waiting for the leader
        run = db.get_run(run_id)
        db.save_run({"run_id": run_id, "status": "awaiting_approval", "trip": run["trip"],
                     "risk": {"level": 2, "reasons": ["سبب تجريبي"], "numbers": {}},
                     "proposal": {"options": OPTIONS, "message": "x", "recipients": ["leader@example.com", "backup@example.com"]},
                     "map": {"route": ROUTE, "alt_routes": ALT, "exits": {"type": "FeatureCollection", "features": []}}},
                    run["trip_id"])
    monkeypatch.setattr(main, "run_agent", fake_agent)

    sent = []
    pdf = tmp_path / "briefing.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    monkeypatch.setattr(act, "make_briefing_pdf", lambda b: {"ok": True, "source": "test", "data": {"path": str(pdf)}})
    monkeypatch.setattr(act, "send_email", lambda to, subject, html, files: sent.append((to, subject, files))
                        or {"ok": True, "source": "test", "data": {}})
    return TestClient(main.app), sent


def new_run(client):
    r = client.post("/api/trips", json=TRIP)
    assert r.status_code == 200, r.text
    return r.json()["run_id"]


def test_health(api):
    client, _ = api
    assert client.get("/health").json()["status"] == "ok"


def test_a_new_trip_starts_the_agent_and_the_run_can_be_read(api):
    client, _ = api
    run_id = new_run(client)
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "awaiting_approval" and run["risk"]["level"] == 2
    assert client.get("/api/runs/r_missing").status_code == 404


@pytest.mark.parametrize("bad", [{"leader_email": "not-an-email"}, {"goal": ""}, {"departure": "next thursday"},
                                 {"destination_point": [95, 35]}, {"group_size": 0}])
def test_bad_trips_are_refused_with_the_reason(api, bad):
    client, _ = api
    r = client.post("/api/trips", json=TRIP | bad)
    assert r.status_code == 422


def test_go_ahead_decision_makes_the_pdf_emails_it_and_schedules(api):
    client, sent = api
    run_id = new_run(client)
    r = client.post(f"/api/runs/{run_id}/decision", json={"option_id": "change_route", "route_id": "r2"})
    assert r.status_code == 200 and r.json()["then"] == "scheduled"
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "scheduled"
    kinds = [(e["kind"], e["title"]) for e in run["events"]]
    assert ("approval", "leader decision") in kinds and ("action", "make_briefing_pdf") in kinds and ("action", "send_email") in kinds
    [(to, subject, files)] = sent
    assert to == ["leader@example.com", "backup@example.com"] and files and "Wadi Mujib" in subject
    pdf = client.get(f"/api/runs/{run_id}/briefing.pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    page = json.dumps(run)                                         # the trip page has no sign-in: no full emails
    assert "leader@example.com" not in page and "backup@example.com" not in page and "l****r@example.com" in page


def test_cancel_ends_the_run(api):
    client, _ = api
    run_id = new_run(client)
    client.post(f"/api/runs/{run_id}/decision", json={"option_id": "cancel"})
    assert client.get(f"/api/runs/{run_id}").json()["status"] == "done"


def test_delay_needs_a_new_time_and_starts_a_new_check(api):
    client, _ = api
    run_id = new_run(client)
    assert client.post(f"/api/runs/{run_id}/decision", json={"option_id": "delay"}).status_code == 422
    r = client.post(f"/api/runs/{run_id}/decision", json={"option_id": "delay", "new_departure": "2026-12-19T09:00:00+03:00"})
    nxt = r.json()["next_run_id"]
    assert nxt and client.get(f"/api/runs/{nxt}").json()["trip"]["departure"] == "2026-12-19T09:00:00+03:00"
    assert client.get(f"/api/runs/{run_id}").json()["status"] == "done"


def test_only_real_options_once_and_only_when_waiting(api):
    client, _ = api
    run_id = new_run(client)
    assert client.post(f"/api/runs/{run_id}/decision", json={"option_id": "go"}).status_code == 400       # not offered
    assert client.post(f"/api/runs/{run_id}/decision", json={"option_id": "change_route", "route_id": "r9"}).status_code == 422
    assert client.post(f"/api/runs/{run_id}/decision", json={"option_id": "cancel"}).status_code == 200
    assert client.post(f"/api/runs/{run_id}/decision", json={"option_id": "cancel"}).status_code == 409   # no second decision


def test_no_pdf_before_a_decision(api):
    client, _ = api
    assert client.get(f"/api/runs/{new_run(client)}/briefing.pdf").status_code == 404


def test_the_log_shows_decisions_with_masked_emails(api):
    client, _ = api
    run_id = new_run(client)
    client.post(f"/api/runs/{run_id}/decision", json={"option_id": "cancel"})
    [row] = client.get("/api/log").json()
    assert row["decision"] == "cancel" and row["decided_by"] == "l****r@example.com" and row["risk_level"] == 2


def test_too_many_new_trips_are_slowed_down(api, monkeypatch):
    client, _ = api
    monkeypatch.setattr(main, "MAX_NEW_TRIPS_PER_HOUR", 2)
    assert [client.post("/api/trips", json=TRIP).status_code for _ in range(3)] == [200, 200, 429]


# --- overview pages (real data; the outside services are pretend here) -----------------------------

WARNING = {"title": "TEST امطار غزيرة", "event": "rain", "area_text": "TEST", "severity": "Moderate",
           "starts_at": "2026-12-14T09:00+03:00", "expires_at": "2026-12-15T09:00+03:00",
           "mentions_rain": True, "mentions_flood": False, "covers_points": True, "language": "ar",
           "text": "long text", "cap_url": "https://example.test/x.xml"}


@pytest.fixture
def services(monkeypatch):
    main._cache.clear()
    calls = []
    monkeypatch.setattr(main, "official_warnings", lambda **kw: calls.append(("warnings", kw)) or
                        {"ok": True, "source": "test", "fetched_at": "x", "data": {"warnings": [WARNING]}})
    monkeypatch.setattr(main, "weather_now", lambda lat, lon: calls.append(("weather", lat, lon)) or
                        {"ok": True, "source": "open-meteo forecast", "fetched_at": "x",
                         "data": {"current": {"temperature_c": 14.2}, "daily": [{"date": "2026-12-14", "rain_mm": 3.1}]}})
    monkeypatch.setattr(main, "geocode", lambda place: {"ok": True, "data": {"lat": 31.44, "lon": 35.70}} if place == "Wadi Mujib"
                        else {"ok": False, "error": f"no place called '{place}'"})
    return calls


def test_overview_counts_real_trips_and_keeps_emails_out(api, services):
    client, _ = api
    run_id = new_run(client)
    client.post(f"/api/runs/{run_id}/decision", json={"option_id": "change_route", "route_id": "r2"})
    o = client.get("/api/overview").json()
    assert o["counts"] == {"active_trips": 1, "participants": 18, "highest_level": 2, "high_risk_trips": 0, "warnings_now": 1}
    [trip] = o["trips"]
    assert trip["run_id"] == run_id and trip["status"] == "scheduled" and trip["level"] == 2
    assert "@" not in str(o)                                            # no email anywhere on public pages
    assert "text" not in o["warnings"][0] and o["levels_over_time"][0]["level"] == 2
    assert {a["kind"] for a in o["activity"]} >= {"approval", "action"}


def test_cancelled_trips_are_not_active(api, services):
    client, _ = api
    client.post(f"/api/runs/{new_run(client)}/decision", json={"option_id": "cancel"})
    assert client.get("/api/overview").json()["counts"]["active_trips"] == 0


def test_weather_for_a_city_a_wadi_and_a_point(api, services):
    client, _ = api
    w = client.get("/api/weather", params={"place": "Amman"}).json()
    assert w["current"]["temperature_c"] == 14.2 and w["daily"][0]["rain_mm"] == 3.1 and w["warnings"][0]["covers_points"]
    assert ("weather", 31.9539, 35.9106) in services                    # a known city needs no lookup
    assert client.get("/api/weather", params={"place": "Wadi Mujib"}).json()["lat"] == 31.44
    assert client.get("/api/weather", params={"lat": 31.5, "lon": 35.6}).status_code == 200
    assert client.get("/api/weather", params={"place": "Nowhere"}).status_code == 404
    assert client.get("/api/weather").status_code == 422


def test_weather_answers_are_reused_for_ten_minutes(api, services):
    client, _ = api
    client.get("/api/weather", params={"place": "Amman"})
    client.get("/api/weather", params={"place": "Amman"})
    assert [c for c in services if c[0] == "weather"] == [("weather", 31.9539, 35.9106)]   # asked once


# --- level 0 choices and the offered roads ---------------------------------------------------------

def with_options(run_id, options):
    """Replace the pretend run's options (TEST data), as the real agent would for another level."""
    run = db.get_run(run_id)
    db.save_run({k: v for k, v in run.items() if k not in ("events", "trip_id", "kind")}
                | {"proposal": run["proposal"] | {"options": options}}, run["trip_id"], run["kind"])


def test_try_again_starts_a_new_check_of_the_same_trip_without_email_or_pdf(api):
    client, sent = api
    run_id = new_run(client)
    with_options(run_id, [{"id": "retry", "label": "x", "why": "x"}, {"id": "cancel", "label": "x", "why": "x"}])
    answer = client.post(f"/api/runs/{run_id}/decision", json={"option_id": "retry"}).json()
    assert answer["then"] == "done" and answer["next_run_id"]
    assert db.get_run(answer["next_run_id"])["trip_id"] == db.get_run(run_id)["trip_id"]
    assert db.get_run(run_id)["status"] == "done" and db.last_decision(run_id)["option_id"] == "retry"
    assert db.get_run(run_id)["next_run_id"] == answer["next_run_id"]          # the page links to it
    assert sent == []


def test_fix_the_trip_ends_the_run_without_email(api):
    client, sent = api
    run_id = new_run(client)
    with_options(run_id, [{"id": "complete_information", "label": "x", "why": "x"}])
    answer = client.post(f"/api/runs/{run_id}/decision", json={"option_id": "complete_information"}).json()
    assert answer == {"status": "done", "then": "done", "next_run_id": None} and sent == []


def test_another_route_must_be_one_of_the_offered_roads(api):
    client, _ = api
    run_id = new_run(client)
    with_options(run_id, [{"id": "change_route", "label": "x", "why": "x", "routes": [{"id": "r3", "crossings": 0}]}])
    assert client.post(f"/api/runs/{run_id}/decision", json={"option_id": "change_route", "route_id": "r2"}).status_code == 422
    assert client.post(f"/api/runs/{run_id}/decision", json={"option_id": "change_route", "route_id": "r3"}).status_code == 200


def test_place_search_for_the_form_map(api, monkeypatch):
    client, _ = api
    main._cache.clear()
    monkeypatch.setattr(main, "geocode", lambda q: {"ok": True, "source": "test", "data": {"name": "TEST " + q, "lat": 31.4, "lon": 35.6, "extra": 1}}
                        if q == "Wadi Mujib" else {"ok": False, "source": "test", "error": "not found"})
    assert client.get("/api/place", params={"q": "Wadi Mujib"}).json() == {"name": "TEST Wadi Mujib", "lat": 31.4, "lon": 35.6}
    assert client.get("/api/place", params={"q": "Nowhere"}).status_code == 404
    assert client.get("/api/place", params={"q": " "}).status_code == 422


def test_the_saved_evidence_is_not_sent_to_the_page(api):
    client, _ = api
    run_id = new_run(client)
    run = db.get_run(run_id)
    db.save_run({k: v for k, v in run.items() if k not in ("events", "trip_id", "kind")} | {"evidence": {"TEST": 1}},
                run["trip_id"], run["kind"])
    assert "evidence" not in client.get(f"/api/runs/{run_id}").json()



def test_the_server_also_serves_the_built_pages(tmp_path, monkeypatch):
    """Online, one server gives both the API and the pages (the Dockerfile copies them to backend/static)."""
    import importlib
    static = main.Path(main.__file__).resolve().parents[1] / "static"
    if static.exists():
        pytest.skip("a real static folder exists here")
    (static / "assets").mkdir(parents=True)
    try:
        (static / "index.html").write_text("<html>TEST app</html>")
        (static / "assets" / "app.js").write_text("console.log('TEST')")
        served = importlib.reload(main)
        client = TestClient(served.app)
        assert client.get("/health").json()["status"] == "ok"                     # API routes come first
        assert "TEST app" in client.get("/runs/r_123").text                       # a page address → the app
        assert "TEST" in client.get("/assets/app.js").text                        # a built file
        assert client.get("/api/nothing-here").status_code == 404                 # not hidden behind the app
        assert "TEST app" in client.get("/../../.env").text                       # never a file outside
    finally:
        import shutil
        shutil.rmtree(static)
        importlib.reload(main)



def test_a_lost_pdf_file_is_made_again_from_the_saved_decision(api, tmp_path, monkeypatch):
    """Online hosts wipe their disk on restart: the briefing link must still work."""
    client, _ = api
    run_id = new_run(client)
    client.post(f"/api/runs/{run_id}/decision", json={"option_id": "cancel"})
    run = db.get_run(run_id)
    gone = tmp_path / "gone.pdf"                                   # the file the run points to no longer exists
    db.save_run({k: v for k, v in run.items() if k not in ("events", "trip_id", "kind")} | {"briefing_pdf": str(gone)},
                run["trip_id"], run["kind"])
    remade = tmp_path / "remade.pdf"
    remade.write_bytes(b"%PDF-1.4 TEST remade")
    monkeypatch.setattr(main, "make_briefing_pdf", lambda briefing: {"ok": True, "data": {"path": str(remade)}})
    r = client.get(f"/api/runs/{run_id}/briefing.pdf")
    assert r.status_code == 200 and b"TEST remade" in r.content
    assert db.get_run(run_id)["briefing_pdf"] == str(remade)
