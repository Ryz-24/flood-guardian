"""The web API: what Hadeel's pages call (contract section 5).

Run it locally from the backend folder:   uvicorn app.main:app --reload
Then open http://localhost:8000/docs to try every route in the browser (FastAPI writes that page itself).

There is no sign-in. A run is reached by its random id (in the page address and in emails), so
whoever has the link acts as the trip leader. Never put the run id anywhere public.
"""
from __future__ import annotations

import re
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

from app import config, db
from app.agent.act import GOES_AHEAD, NEEDS_NEW_TIME, act_on_decision
from app.agent.loop import run_agent, start_run
from app.tools.common import now_iso

app = FastAPI(title="Flash-Flood Trip Guardian", version="0.1")

# Hadeel's page runs on another address while developing (Vite, port 5173); browsers block that
# unless the API says it's allowed. ALLOWED_ORIGINS in .env can list more, separated by commas.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in config.get("ALLOWED_ORIGINS", "http://localhost:5173").split(",") if o.strip()],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

EMAIL = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[A-Za-z]{2,}$")
MAX_NEW_TRIPS_PER_HOUR = 30          # each trip costs real service calls (and AI): stop floods of requests
_recent_trips: deque[float] = deque()


# --- request bodies (FastAPI checks them and answers 422 with the reason if they're wrong) -----------

class TripIn(BaseModel):
    goal: str = Field(min_length=2, max_length=300)
    destination: str | None = Field(default=None, max_length=200)
    destination_point: tuple[float, float] | None = None        # [lat, lon] clicked on the map
    start_point: str | tuple[float, float] | None = None         # a name, or [lat, lon]
    departure: str | None = None                                 # ISO time, e.g. 2026-12-17T09:00:00+03:00
    duration_h: float | None = Field(default=None, gt=0, le=72)
    group_size: int | None = Field(default=None, ge=1, le=500)
    group_type: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=500)
    leader_email: str
    backup_email: str | None = None

    @field_validator("leader_email", "backup_email")
    @classmethod
    def _email(cls, v):
        if v is not None and not EMAIL.match(v.strip()):
            raise ValueError("not an email address")
        return v.strip() if v else v

    @field_validator("departure")
    @classmethod
    def _time(cls, v):
        if v is not None:
            datetime.fromisoformat(v)                            # raises ValueError if unreadable
        return v

    @field_validator("destination_point", "start_point")
    @classmethod
    def _point(cls, v):
        if isinstance(v, tuple) and not (-90 <= v[0] <= 90 and -180 <= v[1] <= 180):
            raise ValueError("impossible coordinate")
        return v


class DecisionIn(BaseModel):
    option_id: str = Field(max_length=40)
    message: str | None = Field(default=None, max_length=500)
    new_departure: str | None = None        # needed for "delay"
    route_id: str | None = None             # which route, for "change_route"

    @field_validator("new_departure")
    @classmethod
    def _time(cls, v):
        if v is not None:
            datetime.fromisoformat(v)
        return v


# --- routes ------------------------------------------------------------------------------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/trips")
def create_trip(trip: TripIn, background: BackgroundTasks):
    """Save the trip, start the agent in the background, and answer straight away with the run id."""
    now = time.monotonic()
    while _recent_trips and now - _recent_trips[0] > 3600:
        _recent_trips.popleft()
    if len(_recent_trips) >= MAX_NEW_TRIPS_PER_HOUR:
        raise HTTPException(429, "too many new trips this hour, try again later")
    _recent_trips.append(now)

    trip_id = db.create_trip(trip.model_dump(exclude_none=True))
    run_id = start_run(trip_id)
    background.add_task(run_agent, run_id)
    return {"run_id": run_id, "trip_id": trip_id}


def _run_or_404(run_id: str) -> dict:
    run = db.get_run(run_id)
    if run is None:
        raise HTTPException(404, "no such run")
    return run


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    """The run object (contract section 5). Pages ask again every few seconds while it is working."""
    return _run_or_404(run_id)


@app.post("/api/runs/{run_id}/decision")
def decide(run_id: str, decision: DecisionIn, background: BackgroundTasks):
    """The human approval checkpoint: the leader's choice. Actions (PDF, email) run in the background."""
    run = _run_or_404(run_id)
    if run["status"] != "awaiting_approval":
        raise HTTPException(409, f"this run is '{run['status']}', not waiting for a decision")
    options = {o["id"] for o in run.get("proposal", {}).get("options", [])}
    if decision.option_id not in options:
        raise HTTPException(400, f"'{decision.option_id}' is not one of the options: {sorted(options)}")
    if decision.option_id in NEEDS_NEW_TIME and not decision.new_departure:
        raise HTTPException(422, "a delay needs new_departure (the new date and time)")
    if decision.option_id == "change_route":
        routes = [run.get("map", {}).get("route", {})] + run.get("map", {}).get("alt_routes", {}).get("features", [])
        ids = {r.get("properties", {}).get("id") for r in routes if r.get("properties")}
        if decision.route_id not in ids:
            raise HTTPException(422, f"change_route needs route_id, one of {sorted(i for i in ids if i)}")

    chosen = decision.model_dump(exclude_none=True) | {"decided_by": run["trip"]["leader_email"], "decided_at": now_iso()}
    db.set_status(run_id, "acting")                              # nobody can decide twice from here on
    background.add_task(act_on_decision, run_id, chosen)

    next_run_id = None
    if decision.option_id in NEEDS_NEW_TIME:                     # check the same trip again for the new time
        new_trip = {k: v for k, v in run["trip"].items() if k != "trip_id"} | {"departure": decision.new_departure}
        next_run_id = start_run(db.create_trip(new_trip), kind="recheck")
        background.add_task(run_agent, next_run_id)
    future = "scheduled" if decision.option_id in GOES_AHEAD else "done"
    return {"status": "acting", "then": future, "next_run_id": next_run_id}


@app.get("/api/runs/{run_id}/briefing.pdf")
def briefing_pdf(run_id: str):
    run = _run_or_404(run_id)
    path = run.get("briefing_pdf")
    if not path or not Path(path).is_file():
        raise HTTPException(404, "no briefing yet: it is made after the leader's decision")
    return FileResponse(path, media_type="application/pdf", filename=f"briefing-{run_id}.pdf")


def mask_email(address: str | None) -> str | None:
    """leader@example.com → l****r@example.com: enough to recognise, not enough to copy."""
    if not address or "@" not in address:
        return address
    name, domain = address.split("@", 1)
    return (name[0] + "*" * max(1, len(name) - 2) + name[-1] if len(name) > 2 else name[0] + "*") + "@" + domain


@app.get("/api/log")
def decision_log():
    """Every run: trip, risk level, decision, who (masked), when (newest first). The page is public, so
    emails are masked."""
    return [row | {"decided_by": mask_email(row.get("decided_by"))} for row in db.decision_log()]
