"""The database: everything the agent must remember between steps and between restarts.

Tables (agreed by the team):
  trips      what the leader asked for (places, time, group, contact emails)
  runs       one agent run for a trip: status, risk, proposal, map (a trip can have several runs:
             the first plan, daily re-checks, monitoring checks)
  events     the step-by-step log of a run (the "agent at work" timeline the judges see)
  decisions  who chose which option, and when (the human approval record)
  tokens     one-time secrets inside email links ("تم الاستلام", go/delay/cancel buttons)

DATABASE_URL in .env picks the database: sqlite:///./flood.db on our computers (a file in backend/,
ignored by git), a Postgres address (Neon) when hosted. The code is the same for both.
JSON values (risk, proposal, ...) are stored as text, which both databases accept.
"""
from __future__ import annotations

import json
import secrets
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import (Column, Integer, MetaData, String, Table, Text, create_engine, func, insert, select,
                        update)
from sqlalchemy.engine import Engine

from app import config
from app.tools.common import AMMAN, now_iso

BACKEND = Path(__file__).resolve().parents[1]
meta = MetaData()

trips = Table(
    "trips", meta,
    Column("trip_id", String(20), primary_key=True),
    Column("created_at", String(32), nullable=False),
    Column("goal", Text, nullable=False),
    Column("departure", String(32)),
    Column("leader_email", String(254), nullable=False),
    Column("backup_email", String(254)),
    Column("details", Text, nullable=False),           # the whole trip as JSON
)
runs = Table(
    "runs", meta,
    Column("run_id", String(20), primary_key=True),
    Column("trip_id", String(20), nullable=False, index=True),
    Column("kind", String(20), nullable=False),         # plan, recheck, precheck, monitor
    Column("status", String(30), nullable=False),
    Column("created_at", String(32), nullable=False),
    Column("updated_at", String(32), nullable=False),
    Column("risk_level", Integer),
    Column("body", Text, nullable=False),               # the run object as JSON (contract section 5)
)
events = Table(
    "events", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(20), nullable=False, index=True),
    Column("seq", Integer, nullable=False),
    Column("body", Text, nullable=False),               # {seq, at, kind, title, detail, tool?, source?, ms?}
)
decisions = Table(
    "decisions", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(20), nullable=False, index=True),
    Column("option_id", String(40), nullable=False),
    Column("decided_by", String(254), nullable=False),
    Column("decided_at", String(32), nullable=False),
    Column("body", Text, nullable=False),
)
tokens = Table(
    "tokens", meta,
    Column("token", String(64), primary_key=True),
    Column("run_id", String(20), nullable=False, index=True),
    Column("kind", String(20), nullable=False),
    Column("created_at", String(32), nullable=False),
    Column("expires_at", String(32), nullable=False),
    Column("used_at", String(32)),
)

_engine: Engine | None = None


def _url(url: str) -> str:
    """Make the address work from any folder and with our Postgres driver."""
    if url.startswith("sqlite:///./"):
        return "sqlite:///" + str(BACKEND / url[len("sqlite:///./"):])
    if url.startswith(("postgres://", "postgresql://")):
        return "postgresql+psycopg://" + url.split("://", 1)[1]
    return url


def connect(url: str | None = None) -> Engine:
    """Open the database (once) and create the tables if they don't exist yet."""
    global _engine
    if url is not None or _engine is None:
        address = _url(url or config.get("DATABASE_URL", "sqlite:///./flood.db"))
        extra = {"connect_args": {"check_same_thread": False}} if address.startswith("sqlite") else {"pool_pre_ping": True}
        _engine = create_engine(address, **extra)
        meta.create_all(_engine)
    return _engine


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(5)}"          # e.g. r_8f2c91a0b3: random, so links can't be guessed


# --- trips ------------------------------------------------------------------------

def create_trip(trip: dict[str, Any]) -> str:
    """Save a new trip and return its id."""
    if not trip.get("goal") or not trip.get("leader_email"):
        raise ValueError("a trip needs at least a goal and a leader_email")
    trip_id = _new_id("t")
    with connect().begin() as db:
        db.execute(insert(trips).values(
            trip_id=trip_id, created_at=now_iso(), goal=trip["goal"], departure=trip.get("departure"),
            leader_email=trip["leader_email"], backup_email=trip.get("backup_email"), details=_dump(trip)))
    return trip_id


def get_trip(trip_id: str) -> dict[str, Any] | None:
    with connect().connect() as db:
        row = db.execute(select(trips.c.details).where(trips.c.trip_id == trip_id)).first()
    return json.loads(row.details) | {"trip_id": trip_id} if row else None


# --- runs -------------------------------------------------------------------------

def new_run_id() -> str:
    return _new_id("r")


def save_run(run: dict[str, Any], trip_id: str, kind: str = "plan") -> str:
    """Save a run object (new or updated). Its events are saved separately with add_event."""
    run_id = run.get("run_id") or new_run_id()
    body = {k: v for k, v in run.items() if k != "events"} | {"run_id": run_id}
    level = (run.get("risk") or {}).get("level")
    values = dict(status=run.get("status", "planning"), updated_at=now_iso(), risk_level=level, body=_dump(body))
    with connect().begin() as db:
        found = db.execute(select(runs.c.run_id).where(runs.c.run_id == run_id)).first()
        if found:
            db.execute(update(runs).where(runs.c.run_id == run_id).values(**values))
        else:
            db.execute(insert(runs).values(run_id=run_id, trip_id=trip_id, kind=kind, created_at=now_iso(), **values))
    return run_id


def set_status(run_id: str, status: str) -> None:
    """Change only the status (e.g. running_tools → awaiting_approval)."""
    with connect().begin() as db:
        row = db.execute(select(runs.c.body).where(runs.c.run_id == run_id)).first()
        if row is None:
            raise KeyError(run_id)
        body = json.loads(row.body) | {"status": status}
        db.execute(update(runs).where(runs.c.run_id == run_id).values(status=status, updated_at=now_iso(), body=_dump(body)))


def get_run(run_id: str) -> dict[str, Any] | None:
    """The run object for GET /api/runs/{id}, with all its events in order."""
    with connect().connect() as db:
        row = db.execute(select(runs).where(runs.c.run_id == run_id)).first()
        if row is None:
            return None
        found = db.execute(select(events.c.body).where(events.c.run_id == run_id).order_by(events.c.seq)).all()
    return json.loads(row.body) | {"status": row.status, "trip_id": row.trip_id, "kind": row.kind,
                                   "events": [json.loads(e.body) for e in found]}


def runs_with_status(status: str) -> list[dict[str, Any]]:
    """Light rows (run_id, trip_id, kind) of every run in this status: for the scheduler."""
    with connect().connect() as db:
        rows = db.execute(select(runs.c.run_id, runs.c.trip_id, runs.c.kind).where(runs.c.status == status)).all()
    return [dict(r._mapping) for r in rows]


# --- events (contract: db.add_event) ----------------------------------------------

_event_lock = threading.Lock()     # the agent asks several sources at once: one timeline line at a time


def add_event(run_id: str, event: dict[str, Any]) -> dict[str, Any]:
    """Append one event to a run's log; `seq` and `at` are filled in if missing. Returns the saved event."""
    with _event_lock, connect().begin() as db:
        last = db.execute(select(func.max(events.c.seq)).where(events.c.run_id == run_id)).scalar()
        saved = {"at": now_iso()} | event | {"seq": (last or 0) + 1}
        db.execute(insert(events).values(run_id=run_id, seq=saved["seq"], body=_dump(saved)))
    return saved


# --- decisions (contract: db.save_decision) ----------------------------------------

def save_decision(run_id: str, decision: dict[str, Any]) -> dict[str, Any]:
    """Record the human's choice: {option_id, decided_by, message?}. Returns it with decided_at."""
    if not decision.get("option_id") or not decision.get("decided_by"):
        raise ValueError("a decision needs an option_id and decided_by")
    saved = {"decided_at": now_iso()} | decision | {"run_id": run_id}
    with connect().begin() as db:
        db.execute(insert(decisions).values(run_id=run_id, option_id=saved["option_id"], decided_by=saved["decided_by"],
                                            decided_at=saved["decided_at"], body=_dump(saved)))
    return saved


def last_decision(run_id: str) -> dict[str, Any] | None:
    with connect().connect() as db:
        row = db.execute(select(decisions.c.body).where(decisions.c.run_id == run_id)
                         .order_by(decisions.c.id.desc())).first()
    return json.loads(row.body) if row else None


# --- the log page (GET /api/log) ---------------------------------------------------

def decision_log(limit: int = 200) -> list[dict[str, Any]]:
    """Every run, newest first: trip, level, decision, who, when."""
    with connect().connect() as db:
        rows = db.execute(select(runs.c.run_id, runs.c.trip_id, runs.c.kind, runs.c.status, runs.c.created_at,
                                 runs.c.risk_level, trips.c.goal, trips.c.departure)
                          .join(trips, trips.c.trip_id == runs.c.trip_id)
                          .order_by(runs.c.created_at.desc()).limit(limit)).all()
    log = []
    for r in rows:
        d = last_decision(r.run_id)
        log.append(dict(r._mapping) | {"decision": d and d["option_id"], "decided_by": d and d["decided_by"],
                                       "decided_at": d and d["decided_at"]})
    return log


# --- tokens for email links ---------------------------------------------------------

def new_token(run_id: str, kind: str, valid_hours: float = 48) -> str:
    """A long random secret for one email link (e.g. /ack/{token})."""
    token = secrets.token_urlsafe(24)
    now = datetime.now(AMMAN)
    with connect().begin() as db:
        db.execute(insert(tokens).values(token=token, run_id=run_id, kind=kind, created_at=now.isoformat(timespec="seconds"),
                                         expires_at=(now + timedelta(hours=valid_hours)).isoformat(timespec="seconds")))
    return token


def use_token(token: str, kind: str) -> dict[str, Any] | None:
    """Check a link's token. Returns {run_id, first_use} if valid, None if unknown, wrong kind or expired.
    A token can be clicked twice (people double-click); `first_use` says whether this was the first time."""
    with connect().begin() as db:
        row = db.execute(select(tokens).where(tokens.c.token == token)).first()
        if row is None or row.kind != kind or datetime.fromisoformat(row.expires_at) < datetime.now(AMMAN):
            return None
        if row.used_at is None:
            db.execute(update(tokens).where(tokens.c.token == token).values(used_at=now_iso()))
        return {"run_id": row.run_id, "first_use": row.used_at is None}


def token_kind(token: str) -> str | None:
    """Which kind of link a token belongs to (e.g. "ack:2"), without using it. None if unknown."""
    with connect().connect() as db:
        row = db.execute(select(tokens.c.kind).where(tokens.c.token == token)).first()
    return row.kind if row else None


def latest_runs(limit: int = 200) -> list[dict[str, Any]]:
    """The newest runs (newest first), each as its run object without events. For the overview pages."""
    with connect().connect() as db:
        rows = db.execute(select(runs).order_by(runs.c.created_at.desc()).limit(limit)).all()
    return [json.loads(r.body) | {"status": r.status, "trip_id": r.trip_id, "kind": r.kind,
                                  "created_at": r.created_at, "risk_level": r.risk_level} for r in rows]


def recent_events(kinds: tuple[str, ...], limit: int = 10) -> list[dict[str, Any]]:
    """The newest events of these kinds across all runs (newest first), each with its run_id."""
    found = []
    with connect().connect() as db:
        rows = db.execute(select(events.c.run_id, events.c.body).order_by(events.c.id.desc()).limit(limit * 20)).all()
    for r in rows:
        event = json.loads(r.body)
        if event.get("kind") in kinds:
            found.append(event | {"run_id": r.run_id})
            if len(found) >= limit:
                break
    return found
