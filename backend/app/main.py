"""The web API: what the frontend's pages call.

Run it locally from the backend folder:   uvicorn app.main:app --reload
Then open http://localhost:8000/docs to try every route in the browser (FastAPI writes that page itself).

There is no sign-in. A run is reached by its random id (in the page address and in emails), so
whoever has the link acts as the trip leader..
"""
from __future__ import annotations

import html
import re
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field, field_validator

from app import config, db
from app.map_data import ensure_map_data, map_data_present
from app.agent import monitor
from app.actions.briefing_pdf import make_briefing_pdf
from app.agent.act import GOES_AHEAD, NEEDS_NEW_TIME, act_on_decision, briefing_for
from app.agent.loop import run_agent, start_run
from app.tools.common import now_iso
from app.tools.geocode import geocode
from app.tools.jmd import official_warnings
from app.tools.weather import weather_now

NO_ACTION = {"retry", "complete_information"}   # level-0 choices: no PDF, no email


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Get the map file if it is missing (online), start the trip monitor (MONITOR=0 in .env turns it
    off), and stop the monitor at the end."""
    print(ensure_map_data(), flush=True)
    stop = monitor.start_background() if config.get("MONITOR", "1").strip() != "0" else None
    yield
    if stop:
        stop.set()


app = FastAPI(title="Flash-Flood Trip Guardian", version="0.2", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in config.get("ALLOWED_ORIGINS", "http://localhost:5173").split(",") if o.strip()],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

EMAIL = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[A-Za-z]{2,}$")
MAX_NEW_TRIPS_PER_HOUR = 30
_recent_trips: deque[float] = deque()


# --- request bodies (FastAPI checks them and answers with the reason if they're wrong) -----------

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


class LocationIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    source: Literal["gps", "manual"]


class TestWarningIn(BaseModel):
    text: str = Field(min_length=3, max_length=300)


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
    return {"status": "ok", "map_data": map_data_present()}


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
    """The run object. Pages ask again every few seconds while it is working. Trip pages have no sign-in
    (anyone with the link can open one), so every email address in it is masked."""
    return hide_emails({k: v for k, v in _run_or_404(run_id).items() if k != "evidence"})  # evidence: for the AI retry only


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
        offered = next(o for o in run["proposal"]["options"] if o["id"] == "change_route")
        if "routes" in offered:                                  # only the roads that cross fewer wadis
            ids = {r["id"] for r in offered["routes"]}
        else:                                                    # runs saved before this rule
            routes = [run.get("map", {}).get("route", {})] + run.get("map", {}).get("alt_routes", {}).get("features", [])
            ids = {r.get("properties", {}).get("id") for r in routes if r.get("properties")}
        if decision.route_id not in ids:
            raise HTTPException(422, f"change_route needs route_id, one of {sorted(i for i in ids if i)}")

    chosen = decision.model_dump(exclude_none=True) | {"decided_by": run["trip"]["leader_email"], "decided_at": now_iso()}
    if decision.option_id in NO_ACTION:                          # nothing to email or record in a PDF
        saved = db.save_decision(run_id, chosen)
        next_run_id = None
        if decision.option_id == "retry":                        # the same trip, checked again from the start
            next_run_id = start_run(run["trip_id"], kind="recheck")
            background.add_task(run_agent, next_run_id)
        body = {k: v for k, v in run.items() if k not in ("events", "trip_id", "kind")}
        db.save_run(body | {"status": "done", "decision": saved, "next_run_id": next_run_id}, run["trip_id"], run["kind"])
        db.add_event(run_id, {"kind": "approval", "title": "leader decision", "detail": decision.option_id,
                              "option_id": decision.option_id})
        return {"status": "done", "then": "done", "next_run_id": next_run_id}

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
    if path and not Path(path).is_file() and run.get("decision"):
        # The PDF was made, but the file is gone (online hosts wipe their disk on every restart).
        # Everything in it is saved in the database, so it is made again from the same run and decision.
        remade = make_briefing_pdf(briefing_for(run, run["decision"]))
        if remade["ok"]:
            path = remade["data"]["path"]
            body = {k: v for k, v in run.items() if k not in ("events", "trip_id", "kind")}
            db.save_run(body | {"briefing_pdf": path}, run["trip_id"], run["kind"])
    if not path or not Path(path).is_file():
        raise HTTPException(404, "no briefing yet: it is made after the leader's decision")
    return FileResponse(path, media_type="application/pdf", filename=f"briefing-{run_id}.pdf")


# --- part 2: after the decision (monitoring, email buttons) -----------------------------------------

def _watched_or_409(run_id: str) -> dict:
    run = _run_or_404(run_id)
    if run["status"] not in monitor.WATCHED:
        raise HTTPException(409, f"this run is '{run['status']}', not being watched")
    if not run.get("monitor"):
        raise HTTPException(409, "monitoring is starting, try again in a few seconds")
    return run


@app.post("/api/runs/{run_id}/location")
def send_location(run_id: str, where: LocationIn, background: BackgroundTasks):
    """The group's position (phone GPS or typed in). A new place (first one, or 500 m from the last) is
    checked straight away; otherwise the next regular check uses it."""
    _watched_or_409(run_id)
    moved = monitor.set_location(run_id, where.lat, where.lon, where.source)
    if moved:
        background.add_task(monitor.step, run_id, True)
    return {"ok": True, "checked_now": moved}


@app.post("/api/runs/{run_id}/test-warning")
def test_warning(run_id: str, warning: TestWarningIn, background: BackgroundTasks):
    """A pretend warning for the demo, labelled TEST INPUT everywhere it shows (timeline, email, page).
    Only for trips watched with the demo clock: real trip leaders never get this."""
    run = _watched_or_409(run_id)
    if run["monitor"]["clock"]["speed"] <= 1:
        raise HTTPException(403, "test warnings are only for the demo clock (DEMO_CLOCK=1)")
    monitor.add_test_warning(run_id, warning.text.strip())
    background.add_task(monitor.step, run_id, True)
    return {"ok": True}


@app.post("/api/runs/{run_id}/alerts/{n}/ack")
def ack_on_page(run_id: str, n: int):
    """The "received" button on the run page (the run's link is the leader's key, as for the decision)."""
    _run_or_404(run_id)
    if monitor.acknowledge(run_id, n, "page") is None:
        raise HTTPException(404, "no such alert")
    return {"ok": True}


class PrecheckIn(BaseModel):
    choice: Literal["go", "delay", "cancel"]


@app.post("/api/runs/{run_id}/precheck")
def precheck_on_page(run_id: str, answer: PrecheckIn):
    """The same three answers as the pre-departure email, from the run page."""
    run = _watched_or_409(run_id)
    if not run["monitor"]["precheck"].get("sent_at"):
        raise HTTPException(409, "the pre-departure check has not been made yet")
    result = monitor.answer_precheck(run_id, answer.choice, "page")
    if not result["ok"]:
        raise HTTPException(409, result["message_en"])
    return result


@app.post("/api/runs/{run_id}/keep-watching")
def keep_watching_on_page(run_id: str):
    """"We are still here": restart monitoring for 3 more hours after it stopped by itself."""
    _run_or_404(run_id)
    answer = monitor.keep_watching(run_id)
    if not answer["ok"]:
        raise HTTPException(409, answer["message_en"])
    return answer


@app.post("/api/runs/{run_id}/end-trip")
def end_trip_on_page(run_id: str):
    """"The trip is over and we left the wadi area", from the run page: monitoring stops."""
    _watched_or_409(run_id)
    return monitor.end_trip(run_id, "page")


def _page(title: str, title_en: str, text: str, text_en: str, button: str = "", run_id: str | None = None) -> HTMLResponse:
    """A small page in Arabic and English for the links inside emails."""
    _, front = monitor._links()
    link = (f'<p><a href="{html.escape(front)}/runs/{html.escape(run_id)}">فتح صفحة الرحلة · Open the trip page</a></p>'
            if run_id else "")
    return HTMLResponse(f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Trip Guardian</title>
<style>body{{font-family:Arial,sans-serif;background:#080f1e;color:#e2e8f0;display:flex;justify-content:center;padding:40px 16px}}
main{{background:#101c30;border:1px solid #1e2b42;border-radius:14px;padding:28px;max-width:520px;width:100%}}
.en{{direction:ltr;text-align:left;color:#8493a9}} a{{color:#60a5fa}}
button{{font-size:17px;padding:12px 22px;border:0;border-radius:9px;background:#2563eb;color:#fff;cursor:pointer}}</style></head>
<body><main><h2>{html.escape(title)}</h2><p>{html.escape(text)}</p>
<div class="en"><h3>{html.escape(title_en)}</h3><p>{html.escape(text_en)}</p></div>{button}{link}</main></body></html>""")


def _confirm_button(label: str) -> str:
    # The link in the email only OPENS this page; the change happens when the person presses the button.
    # Email programs open links by themselves to check them for viruses, and that must not count as an answer.
    return f'<form method="post"><button type="submit">{html.escape(label)}</button></form>'


BAD_LINK = ("الرابط غير صالح", "Invalid link", "هذا الرابط غير معروف أو انتهت صلاحيته.", "This link is unknown or has expired.")
CHOICES = {"go": ("الرحلة مستمرة", "The trip goes ahead"), "delay": ("تأجيل الرحلة", "Delay the trip"),
           "cancel": ("إلغاء الرحلة", "Cancel the trip")}


@app.get("/ack/{token}", response_class=HTMLResponse)
def ack_page(token: str):
    if not (db.token_kind(token) or "").startswith("ack:"):
        return _page(*BAD_LINK)
    return _page("تأكيد استلام التنبيه", "Confirm you received the alert",
                 "اضغط الزر ليعرف النظام أنك استلمت التنبيه.", "Press the button so the system knows you got the alert.",
                 _confirm_button("تم الاستلام · Received"))


@app.post("/ack/{token}", response_class=HTMLResponse)
def ack_confirm(token: str):
    kind = db.token_kind(token) or ""
    used = db.use_token(token, kind) if kind.startswith("ack:") else None
    if used is None:
        return _page(*BAD_LINK)
    monitor.acknowledge(used["run_id"], int(kind.split(":")[1]), "email")
    return _page("تم الاستلام", "Received", "شكراً، سُجّل استلامك للتنبيه.", "Thank you, your confirmation was recorded.",
                 run_id=used["run_id"])


@app.get("/end/{token}", response_class=HTMLResponse)
def end_page(token: str):
    if db.token_kind(token) != "end":
        return _page(*BAD_LINK)
    return _page("انتهاء الرحلة", "End of the trip",
                 "اضغط الزر فقط إذا انتهت الرحلة وغادرت المجموعة منطقة الأودية. ستتوقف الفحوص والتنبيهات.",
                 "Press the button only if the trip is over and the group has left the wadi area. Checks and alerts will stop.",
                 _confirm_button("انتهت الرحلة · The trip is over"))


@app.post("/end/{token}", response_class=HTMLResponse)
def end_confirm(token: str):
    used = db.use_token(token, "end")
    if used is None:
        return _page(*BAD_LINK)
    answer = monitor.end_trip(used["run_id"], "email")
    return _page("انتهت الرحلة" if answer["ok"] else "لم يُسجّل", "The trip is over" if answer["ok"] else "Not recorded",
                 answer["message"], answer["message_en"], run_id=used["run_id"])


@app.get("/precheck/{token}/{choice}", response_class=HTMLResponse)
def precheck_page(token: str, choice: Literal["go", "delay", "cancel"]):
    if db.token_kind(token) != "precheck":
        return _page(*BAD_LINK)
    ar, en = CHOICES[choice]
    return _page(f"فحص ما قبل الانطلاق: {ar}", f"Pre-departure check: {en}", "اضغط الزر لتأكيد اختيارك.",
                 "Press the button to confirm your choice.", _confirm_button(f"تأكيد · Confirm: {ar}"))


@app.post("/precheck/{token}/{choice}", response_class=HTMLResponse)
def precheck_confirm(token: str, choice: Literal["go", "delay", "cancel"]):
    used = db.use_token(token, "precheck")
    if used is None:
        return _page(*BAD_LINK)
    answer = monitor.answer_precheck(used["run_id"], choice, "email")
    ar, en = CHOICES[choice]
    return _page(ar if answer["ok"] else "لم يُسجّل الاختيار", en if answer["ok"] else "Choice not recorded",
                 answer["message"], answer["message_en"], run_id=used["run_id"])


def mask_email(address: str | None) -> str | None:
    """leader@example.com → l****r@example.com: enough to recognise, not enough to copy."""
    if not address or "@" not in address:
        return address
    name, domain = address.split("@", 1)
    return (name[0] + "*" * max(1, len(name) - 2) + name[-1] if len(name) > 2 else name[0] + "*") + "@" + domain


ANY_EMAIL = re.compile(r"[^@\s<>,;:()\[\]\"']+@[^@\s<>,;:()\[\]\"']+\.[A-Za-z]{2,}")


def hide_emails(value):
    """The same object with every email address inside it masked (for pages anyone can open)."""
    if isinstance(value, dict):
        return {k: hide_emails(v) for k, v in value.items()}
    if isinstance(value, list):
        return [hide_emails(v) for v in value]
    if isinstance(value, str) and "@" in value:
        return ANY_EMAIL.sub(lambda m: mask_email(m.group(0)), value)
    return value


@app.get("/api/log")
def decision_log():
    """Every run: trip, risk level, decision, who (masked), when (newest first). The page is public, so
    emails are masked."""
    return [row | {"decided_by": mask_email(row.get("decided_by"))} for row in db.decision_log()]


# --- overview pages: Dashboard, Live map, Weather (real data only) ---------------------------------

ACTIVE = {"understanding", "planning", "running_tools", "awaiting_approval", "acting", "scheduled", "monitoring"}
CACHE_S = 600                     # outside services are asked at most every 10 minutes per question
_cache: dict[str, tuple[float, object]] = {}

# The cities on the pages' lists (same points as the Live map). Anything else is looked up with geocode.
CITIES = {
    "Amman": (31.9539, 35.9106), "Zarqa": (32.0728, 36.0880), "Irbid": (32.5556, 35.8500),
    "Aqaba": (29.5321, 35.0063), "Petra": (30.3285, 35.4444), "Dead Sea": (31.5590, 35.5800),
    "Jerash": (32.2803, 35.8993), "Ajloun": (32.3326, 35.7517), "Madaba": (31.7167, 35.7939), "Karak": (31.1853, 35.7048),
    "Balqa": (32.0392, 35.7272), "Mafraq": (32.3406, 36.2080), "Tafilah": (30.8375, 35.6042), "Maan": (30.1962, 35.7360),
}


def _cached(key: str, make, keep=lambda value: True):
    """Reuse an answer for 10 minutes. Failed answers are not kept, so the next visit tries again."""
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_S:
        return hit[1]
    value = make()
    if keep(value):
        _cache[key] = (time.monotonic(), value)
    return value


def _ok(result) -> bool:
    return isinstance(result, dict) and result.get("ok") is True


WARNING_FIELDS = ("title", "event", "area_text", "severity", "starts_at", "expires_at", "mentions_rain",
                  "mentions_flood", "covers_points", "language")


def _warnings(result) -> tuple[list, str | None]:
    if not _ok(result):
        return [], (result or {}).get("error", "warnings unavailable")
    return [{k: w.get(k) for k in WARNING_FIELDS} for w in result["data"]["warnings"]], None


@app.get("/api/overview")
def overview():
    """Real numbers for the Dashboard and the Live map: the trips the agent has checked (newest run of
    each trip), the official warnings in force now, and the latest activity. No emails or names."""
    newest: dict[str, dict] = {}
    for run in db.latest_runs():
        newest.setdefault(run["trip_id"], run)
    trips = []
    for run in newest.values():
        trip = run.get("trip") or {}
        places = (run.get("map") or {}).get("places", {}).get("features", [])
        dest = next((f["geometry"]["coordinates"] for f in places if f.get("properties", {}).get("role") == "destination"), None)
        trips.append({
            "run_id": run["run_id"], "goal": trip.get("goal"), "destination": trip.get("destination"),
            "departure": trip.get("departure"), "group_size": trip.get("group_size"), "group_type": trip.get("group_type"),
            "status": run["status"], "level": (run.get("risk") or {}).get("level"), "created_at": run["created_at"],
            "position": [dest[1], dest[0]] if dest else None,            # GeoJSON is [lon, lat]; pages want [lat, lon]
        })
    active = [t for t in trips if t["status"] in ACTIVE]
    levels = [t["level"] for t in active if t["level"] is not None]
    warnings, problem = _warnings(_cached("warnings:now", official_warnings, _ok))
    activity = []
    for e in db.recent_events(("risk", "approval", "action", "monitor", "error"), 8):
        if e["kind"] == "approval":                                     # its detail names who decided: keep it private
            e = e | {"detail": e.get("option_id", ""), "detail_en": e.get("option_id", "")}
        activity.append(hide_emails({k: e.get(k) for k in ("run_id", "at", "kind", "title", "detail", "detail_en")}))
    return {
        "counts": {"active_trips": len(active), "participants": sum(t["group_size"] or 0 for t in active),
                   "highest_level": max(levels) if levels else None, "high_risk_trips": levels.count(3),
                   "warnings_now": len(warnings)},
        "trips": trips[:50],
        "warnings": warnings,
        "warnings_problem": problem,
        "activity": activity,
        "levels_over_time": [{"at": t["created_at"], "level": t["level"]}
                             for t in sorted(trips, key=lambda t: t["created_at"]) if t["level"] is not None][-30:],
    }


@app.get("/api/place")
def find_place(q: str):
    """Where a typed name is (for the form's map): {name, lat, lon}. The leader then pins the exact spot."""
    if not q.strip() or len(q) > 100:
        raise HTTPException(422, "give a place name (at most 100 letters)")
    found = _cached(f"geocode:{q.strip()}", lambda: geocode(q.strip()), _ok)
    if not _ok(found):
        raise HTTPException(404, found.get("error", "place not found"))
    return {k: found["data"][k] for k in ("name", "lat", "lon")}


@app.get("/api/weather")
def weather(place: str | None = None, lat: float | None = None, lon: float | None = None):
    """Real weather for the Weather page: now and the next 7 days (Open-Meteo), plus the official warnings
    in force there now (JMD). Give a place name, or lat and lon."""
    if lat is None or lon is None:
        if not place or len(place) > 100:
            raise HTTPException(422, "give a place, or lat and lon")
        if place in CITIES:
            lat, lon = CITIES[place]
        else:
            found = _cached(f"geocode:{place}", lambda: geocode(place), _ok)
            if not _ok(found):
                raise HTTPException(404, found.get("error", "place not found"))
            lat, lon = found["data"]["lat"], found["data"]["lon"]
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HTTPException(422, "impossible coordinate")
    spot = f"{round(lat, 3)},{round(lon, 3)}"
    now = _cached(f"weather:{spot}", lambda: weather_now(lat, lon), _ok)
    if not _ok(now):
        raise HTTPException(502, f"weather unavailable: {now.get('error')}")
    warnings, problem = _warnings(_cached(f"warnings:{spot}", lambda: official_warnings(points=[(lat, lon)]), _ok))
    return {"place": place, "lat": lat, "lon": lon, "source": now["source"], "fetched_at": now["fetched_at"],
            **now["data"], "warnings": warnings, "warnings_problem": problem}


# --- the web pages, when they are served by this same server (online: see the Dockerfile) ---------
# Locally the pages run on their own (npm run dev, port 5173) and this folder does not exist.
STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
NOT_PAGES = ("api/", "ack/", "precheck/", "end/", "health", "docs", "openapi.json")

if STATIC_DIR.is_dir():
    @app.get("/{path:path}", include_in_schema=False)
    def web_page(path: str):
        """A file of the built pages (scripts, styles, pictures), or index.html for a page address like
        /runs/r_123 (the React app reads the address and shows the right page)."""
        if path.startswith(NOT_PAGES):
            raise HTTPException(404, "not found")
        wanted = (STATIC_DIR / path).resolve()
        if path and wanted.is_file() and STATIC_DIR.resolve() in wanted.parents:   # never outside the folder
            return FileResponse(wanted)
        return FileResponse(STATIC_DIR / "index.html")
