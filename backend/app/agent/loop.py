"""The agent loop: from a saved trip to a risk decision waiting for the leader's approval.

    start_run(trip_id)  -> run_id     instant: the API answers the leader straight away
    run_agent(run_id)                 the real work, in the background:

    understanding  read the trip, work out the time window
    planning       write the plan (which tools, in which order, and why), shown to the leader
    running_tools  call each tool; every call and result is saved as an event (the live timeline)
                   then Gemini judges the risk from the evidence (decision.py)
    awaiting_approval   options for the leader; nothing happens until a human chooses

Every step is saved in the database as it happens, so the web page can show the agent at work,
and a server restart never loses a run. A failing tool is recorded and the loop goes on: the AI is
told which evidence is missing (and must answer level 0 if it is critical evidence).
"""
from __future__ import annotations

import time
import traceback
from datetime import date, datetime, timedelta
from typing import Any, Callable

from app import db
from app.agent.assessment import build_run, missing_fields
from app.tools.basins import upstream_basin
from app.tools.common import AMMAN
from app.tools.exits import find_exit
from app.tools.geocode import geocode
from app.tools.jmd import official_warnings
from app.tools.routes import latlon_points, road_routes
from app.tools.waterways import road_crossings, waterways_near
from app.tools.weather import ENSEMBLE_MAX_DAYS, rain_ensemble, rain_forecast, rain_history

DEFAULT_DURATION_H = 6
BASIN_SAMPLES = 20


def _when(text: str) -> datetime:
    t = datetime.fromisoformat(text)
    return t if t.tzinfo else t.replace(tzinfo=AMMAN)


def _summary(name: str, r: dict) -> str:
    """One short Arabic line for the timeline."""
    if not r.get("ok"):
        return "تعذّر: " + str(r.get("error", ""))[:160]
    d = r["data"]
    backup = " (من الخريطة الاحتياطية)" if str(d.get("answered_by", "")).startswith("hydrorivers") else ""
    if name.startswith("geocode"):
        return f"{d['name']} ({d['lat']}, {d['lon']})"
    if name == "road_routes":
        return f"{d['count']} طريق، الأسرع {d['routes'][0]['duration_min']} دقيقة"
    if name.startswith("road_crossings"):
        return f"{d['count']} نقطة يقطع فيها الطريق وادياً" + backup
    if name == "waterways_near":
        return ("الوجهة داخل مجرى وادٍ أو بجانبه" if d["any_in_wadi"] else "لا يوجد مجرى وادٍ بجانب الوجهة") + backup
    if name == "upstream_basin":
        return f"مساحة الأرض التي تصب في الوجهة {d['area_km2']} كم²"
    if name in ("rain_forecast", "rain_history"):
        return f"أقصى مطر خلال 3 ساعات {d['max_3h_mm']} ملم، المجموع {d['total_mm']} ملم"
    if name == "rain_ensemble":
        return f"{round(d['share_above'] * 100)}% من التوقعات تتجاوز {d['threshold_3h_mm']} ملم خلال 3 ساعات"
    if name == "official_warnings":
        return f"{d['count']} تحذير رسمي في وقت الرحلة"
    if name == "find_exit":
        return (f"مكان مرتفع {d['climb_m']} م على بعد {d['walk_min']} دقيقة مشياً" if d["found"]
                else "لم يُعثر على مكان مرتفع قريب")
    return "تم"


class _Recorder:
    """Calls tools and writes each call and result to the run's timeline."""

    def __init__(self, run_id: str):
        self.run_id, self.results = run_id, {}

    def note(self, kind: str, title: str, detail: str, **extra) -> None:
        db.add_event(self.run_id, {"kind": kind, "title": title, "detail": detail, **extra})

    def call(self, name: str, why: str, fn: Callable, *args, **kwargs) -> dict:
        tool = name.split(":")[0]
        self.note("tool_call", name, why, tool=tool)
        started = time.monotonic()
        result = fn(*args, **kwargs)
        ms = round((time.monotonic() - started) * 1000)
        self.results[name] = result
        self.note("tool_result", name, _summary(name, result), tool=tool, source=result.get("source"),
                  ok=result.get("ok"), ms=ms)
        return result


def _place(rec: _Recorder, value, role: str, why: str):
    """A place is either [lat, lon] (clicked on the map) or a name to look up. Returns (lat, lon, name) or None."""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        lat, lon = float(value[0]), float(value[1])
        rec.note("tool_result", f"geocode:{role}", f"مكان محدد على الخريطة ({lat}, {lon})", tool="map")
        return lat, lon, role
    if isinstance(value, str) and value.strip():
        r = rec.call(f"geocode:{role}", why, geocode, value)
        if r["ok"]:
            return r["data"]["lat"], r["data"]["lon"], r["data"]["name"]
    return None


def _plan(trip: dict, has_start: bool, is_past: bool) -> list[dict]:
    steps = [("geocode", "تحديد مكان الوجهة على الخريطة")]
    if has_start:
        steps += [("road_routes", "إيجاد الطرق من نقطة الانطلاق إلى الوجهة"),
                  ("road_crossings", "فحص الأماكن التي تقطع فيها الطرق الأودية")]
    steps += [("waterways_near", "هل الوجهة داخل مجرى وادٍ أو بجانبه؟"),
              ("upstream_basin", "تحديد كل الأرض التي تصب مياهها في الوجهة"),
              ("rain_history" if is_past else "rain_forecast", "كمية المطر فوق هذه الأرض وقت الرحلة")]
    if not is_past:
        steps.append(("rain_ensemble", "مدى ثقة توقعات المطر"))
    steps += [("official_warnings", "تحذيرات دائرة الأرصاد الجوية الرسمية"),
              ("find_exit", "أقرب مكان مرتفع يمكن المشي إليه من الوجهة"),
              ("AI risk assessment", "تقييم الخطر بالذكاء الاصطناعي من كل الأدلة")]
    return [{"step": i, "tool": t, "why": w} for i, (t, w) in enumerate(steps, start=1)]


def start_run(trip_id: str, kind: str = "plan") -> str:
    """Create the run straight away (status 'understanding') and return its id."""
    trip = db.get_trip(trip_id)
    if trip is None:
        raise KeyError(trip_id)
    return db.save_run({"status": "understanding", "trip": trip, "plan": []}, trip_id, kind)


def run_agent(run_id: str) -> dict[str, Any]:
    """Do the whole run. Never raises: an unexpected crash ends as status 'error' with the reason logged."""
    run = db.get_run(run_id)
    trip, trip_id = run["trip"], run["trip_id"]
    rec = _Recorder(run_id)
    try:
        return _run(run_id, trip, trip_id, run.get("kind", "plan"), rec)
    except Exception as e:                                       # a bug, not a tool failure: say so, don't hide it
        rec.note("error", "agent error", f"{type(e).__name__}: {e}", trace=traceback.format_exc()[-1500:])
        db.set_status(run_id, "error")
        return db.get_run(run_id)


def _run(run_id: str, trip: dict, trip_id: str, kind: str, rec: _Recorder) -> dict[str, Any]:
    missing = missing_fields(trip)
    if missing:                                                  # nothing to check: level 0 straight away
        rec.note("risk", "trip risk", "معلومات الرحلة ناقصة: " + "، ".join(missing))
        final = build_run(trip, {}, run_id=run_id)
        db.save_run(final, trip_id, kind)
        return db.get_run(run_id)

    # understanding: the time window
    start = _when(trip["departure"])
    end = start + timedelta(hours=float(trip.get("duration_h") or DEFAULT_DURATION_H))
    now = datetime.now(AMMAN)
    is_past = start.date() < date.today()                         # a replay of a past day (e.g. the 2018 flood)
    window = {"start": start.isoformat(timespec="minutes"), "end": end.isoformat(timespec="minutes")}

    # planning
    db.set_status(run_id, "planning")
    plan = _plan(trip, bool(trip.get("start_point")), is_past)
    db.save_run({"run_id": run_id, "status": "planning", "trip": trip, "plan": plan, "window": window}, trip_id, kind)
    rec.note("plan", "plan", "، ".join(s["tool"] for s in plan))

    # running_tools
    db.set_status(run_id, "running_tools")
    places = {}
    dest = _place(rec, trip.get("destination_point") or trip.get("destination") or trip["goal"], "destination",
                  "تحديد مكان الوجهة على الخريطة")
    if dest is None:
        rec.note("risk", "trip risk", "لم نتمكن من تحديد مكان الوجهة")
        final = build_run(trip, rec.results, run_id=run_id, plan=plan)
        db.save_run(final | {"window": window}, trip_id, kind)
        return db.get_run(run_id)
    places["destination"] = dest
    d_lat, d_lon = dest[0], dest[1]

    start_place = _place(rec, trip.get("start_point"), "start", "تحديد نقطة الانطلاق") if trip.get("start_point") else None
    check_points = [(d_lat, d_lon)]
    if start_place:
        places["start"] = start_place
        check_points.append((start_place[0], start_place[1]))
        routes = rec.call("road_routes", "إيجاد الطرق من نقطة الانطلاق إلى الوجهة", road_routes,
                          (start_place[0], start_place[1]), (d_lat, d_lon))
        for r in routes["data"]["routes"] if routes["ok"] else []:
            rec.call(f"road_crossings:{r['id']}", f"فحص الأودية على الطريق {r['id']}", road_crossings,
                     latlon_points(r["line"]))

    rec.call("waterways_near", "هل الوجهة داخل مجرى وادٍ أو بجانبه؟", waterways_near, [(d_lat, d_lon)])
    basin = rec.call("upstream_basin", "تحديد كل الأرض التي تصب مياهها في الوجهة", upstream_basin,
                     d_lat, d_lon, samples=BASIN_SAMPLES)
    rain_points = [tuple(p) for p in basin["data"]["sample_points"]] if basin["ok"] else [(d_lat, d_lon)]

    if is_past:
        rec.call("rain_forecast", "كمية المطر التي هطلت فعلاً فوق هذه الأرض في ذلك اليوم", rain_history,
                 rain_points, start.date())
    else:
        rec.call("rain_forecast", "كمية المطر المتوقعة فوق هذه الأرض وقت الرحلة", rain_forecast,
                 rain_points, start, end)
        if start.date() <= date.today() + timedelta(days=ENSEMBLE_MAX_DAYS):
            rec.call("rain_ensemble", "مدى ثقة توقعات المطر", rain_ensemble, rain_points, start, end)
        else:
            rec.note("tool_result", "rain_ensemble", f"لم يُفحص: الرحلة بعد أكثر من {ENSEMBLE_MAX_DAYS} أيام",
                     tool="rain_ensemble", ok=None)

    rec.call("official_warnings", "تحذيرات دائرة الأرصاد الجوية الرسمية", official_warnings,
             check_points, start.isoformat(), end.isoformat())
    rec.call("find_exit", "أقرب مكان مرتفع يمكن المشي إليه من الوجهة", find_exit, d_lat, d_lon)

    # the AI decision (Gemini), then the options for the leader
    rec.note("tool_call", "AI risk assessment", "تقييم الخطر بالذكاء الاصطناعي من كل الأدلة", tool="gemini")
    started = time.monotonic()
    final = build_run(trip, rec.results, run_id=run_id, plan=plan, places=places)
    risk = final["risk"]
    rec.note("risk", "trip risk", f"المستوى {risk['level']}: " + " | ".join(risk["reasons"]),
             ms=round((time.monotonic() - started) * 1000), problem=risk.get("problem"))
    db.save_run(final | {"window": window}, trip_id, kind)
    rec.note("approval", "waiting for the leader", "بانتظار قرار قائد الرحلة")
    return db.get_run(run_id)
