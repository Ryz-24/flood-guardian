"""Tests for the database. Each test gets its own empty database file in a temporary folder.
The trip below is made up (TEST data, team-style example addresses)."""
import pytest

from app import db

TRIP = {"goal": "TEST رحلة إلى وادي الموجب", "destination": "Wadi Mujib", "departure": "2026-12-17T09:00:00+03:00",
        "group_size": 18, "group_type": "school", "leader_email": "leader@example.com", "backup_email": "backup@example.com"}


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "_engine", None)              # forget any open database (restored after the test)
    db.connect(f"sqlite:///{tmp_path / 'test.db'}")


def test_trip_is_saved_and_read_back_with_arabic():
    trip_id = db.create_trip(TRIP)
    assert trip_id.startswith("t_")
    back = db.get_trip(trip_id)
    assert back["goal"] == TRIP["goal"] and back["group_size"] == 18 and back["trip_id"] == trip_id
    assert db.get_trip("t_missing") is None
    with pytest.raises(ValueError):
        db.create_trip({"goal": "no email"})


def test_run_is_saved_updated_and_read_with_its_events():
    trip_id = db.create_trip(TRIP)
    run_id = db.save_run({"status": "running_tools", "plan": [{"step": 1}]}, trip_id)
    db.add_event(run_id, {"kind": "tool_call", "title": "rain_forecast"})
    db.add_event(run_id, {"kind": "tool_result", "title": "rain_forecast", "detail": "12.8 mm"})
    db.save_run({"run_id": run_id, "status": "awaiting_approval", "risk": {"level": 3, "reasons": ["سبب"]}}, trip_id)

    run = db.get_run(run_id)
    assert run["status"] == "awaiting_approval" and run["risk"]["level"] == 3 and run["trip_id"] == trip_id
    assert [e["seq"] for e in run["events"]] == [1, 2] and run["events"][1]["detail"] == "12.8 mm"
    assert all(e["at"] for e in run["events"])
    assert db.get_run("r_missing") is None


def test_status_changes_and_the_scheduler_can_find_runs():
    trip_id = db.create_trip(TRIP)
    run_id = db.save_run({"status": "awaiting_approval"}, trip_id)
    db.set_status(run_id, "monitoring")
    assert db.get_run(run_id)["status"] == "monitoring"
    assert db.runs_with_status("monitoring") == [{"run_id": run_id, "trip_id": trip_id, "kind": "plan"}]
    with pytest.raises(KeyError):
        db.set_status("r_missing", "done")


def test_decision_is_recorded_and_shows_in_the_log():
    trip_id = db.create_trip(TRIP)
    run_id = db.save_run({"status": "awaiting_approval", "risk": {"level": 2}}, trip_id)
    saved = db.save_decision(run_id, {"option_id": "delay", "decided_by": "leader@example.com"})
    assert saved["decided_at"] and db.last_decision(run_id)["option_id"] == "delay"
    [row] = db.decision_log()
    assert (row["run_id"], row["risk_level"], row["decision"], row["decided_by"]) == (run_id, 2, "delay", "leader@example.com")
    with pytest.raises(ValueError):
        db.save_decision(run_id, {"option_id": "go"})          # who decided is required


def test_email_link_tokens():
    trip_id = db.create_trip(TRIP)
    run_id = db.save_run({"status": "monitoring"}, trip_id)
    token = db.new_token(run_id, "ack")
    assert len(token) >= 30                                       # long and random: can't be guessed
    assert db.use_token(token, "ack") == {"run_id": run_id, "first_use": True}
    assert db.use_token(token, "ack") == {"run_id": run_id, "first_use": False}   # a double-click still works
    assert db.use_token(token, "precheck") is None                # wrong kind of link
    assert db.use_token("made-up", "ack") is None

    old = db.new_token(run_id, "ack", valid_hours=-1)             # already expired
    assert db.use_token(old, "ack") is None


def test_postgres_addresses_use_our_driver_and_sqlite_paths_are_fixed():
    assert db._url("postgresql://u:p@host/db").startswith("postgresql+psycopg://")
    assert db._url("postgres://u:p@host/db").startswith("postgresql+psycopg://")
    assert db._url("sqlite:///./flood.db") == "sqlite:///" + str(db.BACKEND / "flood.db")   # always backend/flood.db
