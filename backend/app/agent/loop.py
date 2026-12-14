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


def _summary(name: str, r: dict) -> tuple[str, str]:
    """One short line for the timeline, as (Arabic, English)."""
    if not r.get("ok"):
        error = str(r.get("error", ""))[:160]
        return "تعذّر: " + error, "Failed: " + error
    d = r["data"]
    backup = str(d.get("answered_by", "")).startswith("hydrorivers")
    b_ar, b_en = (" (من الخريطة الاحتياطية)", " (from the backup map)") if backup else ("", "")
    if name.startswith("geocode"):
        line = f"{d['name']} ({d['lat']}, {d['lon']})"
        return line, line
    if name == "road_routes":
        n, fastest = d["count"], d["routes"][0]["duration_min"]
        return f"{n} طريق، الأسرع {fastest} دقيقة", f"{n} route(s), the fastest takes {fastest} min"
    if name.startswith("road_crossings"):
        n = d["count"]
        return f"{n} نقطة يقطع فيها الطريق وادياً" + b_ar, f"{n} place(s) where the road crosses a wadi" + b_en
    if name == "waterways_near":
        if d["any_in_wadi"]:
            return "الوجهة داخل مجرى وادٍ أو بجانبه" + b_ar, "The destination is in or next to a wadi channel" + b_en
        return "لا يوجد مجرى وادٍ بجانب الوجهة" + b_ar, "No wadi channel next to the destination" + b_en
    if name == "upstream_basin":
        a = d["area_km2"]
        return f"مساحة الأرض التي تصب في الوجهة {a} كم²", f"Land draining to the destination: {a} km²"
    if name in ("rain_forecast", "rain_history"):
        m, t = d["max_3h_mm"], d["total_mm"]
        return f"أقصى مطر خلال 3 ساعات {m} ملم، المجموع {t} ملم", f"Most rain in 3 hours: {m} mm, total {t} mm"
    if name == "rain_ensemble":
        share, th = round(d["share_above"] * 100), d["threshold_3h_mm"]
        return (f"{share}% من التوقعات تتجاوز {th} ملم خلال 3 ساعات",
                f"{share}% of the forecasts go above {th} mm in 3 hours")
    if name == "official_warnings":
        n = d["count"]
        return f"{n} تحذير رسمي في وقت الرحلة", f"{n} official warning(s) during the trip"
    if name == "find_exit":
        if d["found"]:
            return (f"مكان مرتفع {d['climb_m']} م على بعد {d['walk_min']} دقيقة مشياً",
                    f"High ground {d['climb_m']} m up, {d['walk_min']} min on foot")
        return "لم يُعثر على مكان مرتفع قريب", "No nearby high ground was found"
    return "تم", "Done"


class _Recorder:
    """Calls tools and writes each call and result to the run's timeline."""

    def __init__(self, run_id: str):
        self.run_id, self.results = run_id, {}

    def note(self, kind: str, title: str, detail: str | tuple[str, str], **extra) -> None:
        # detail is Arabic, or (Arabic, English): the English copy goes in "detail_en" for the English page
        if isinstance(detail, tuple):
            detail, extra["detail_en"] = detail
        db.add_event(self.run_id, {"kind": kind, "title": title, "detail": detail, **extra})

    def call(self, name: str, why: str | tuple[str, str], fn: Callable, *args, **kwargs) -> dict:
        tool = name.split(":")[0]
        self.note("tool_call", name, why, tool=tool)
        started = time.monotonic()
        result = fn(*args, **kwargs)
        ms = round((time.monotonic() - started) * 1000)
        self.results[name] = result
        self.note("tool_result", name, _summary(name, result), tool=tool, source=result.get("source"),
                  ok=result.get("ok"), ms=ms)
        return result


def _place(rec: _Recorder, value, role: str, why, label: str | None = None):
    """A place is either [lat, lon] (pinned on the map or the phone's location) or a name to look up.
    Returns (lat, lon, name) or None."""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        lat, lon = float(value[0]), float(value[1])
        rec.note("tool_result", f"geocode:{role}", (f"مكان محدد على الخريطة ({lat}, {lon})", f"Place picked on the map ({lat}, {lon})"),
                 tool="map")
        return lat, lon, label or role
    if isinstance(value, str) and value.strip():
        r = rec.call(f"geocode:{role}", why, geocode, value)
        if r["ok"]:
            return r["data"]["lat"], r["data"]["lon"], r["data"]["name"]
    return None


def _plan(trip: dict, has_start: bool, is_past: bool) -> list[dict]:
    steps = [("geocode", "تحديد مكان الوجهة على الخريطة", "Find the destination on the map")]
    if has_start:
        steps += [("road_routes", "إيجاد الطرق من نقطة الانطلاق إلى الوجهة", "Find the roads from the start to the destination"),
                  ("road_crossings", "فحص الأماكن التي تقطع فيها الطرق الأودية", "Check where the roads cross wadis")]
    steps += [("waterways_near", "هل الوجهة داخل مجرى وادٍ أو بجانبه؟", "Is the destination in or next to a wadi channel?"),
              ("upstream_basin", "تحديد كل الأرض التي تصب مياهها في الوجهة",
               "Find all the land whose water drains to the destination"),
              ("rain_history" if is_past else "rain_forecast", "كمية المطر فوق هذه الأرض وقت الرحلة",
               "How much rain falls on this land during the trip")]
    if not is_past:
        steps.append(("rain_ensemble", "مدى ثقة توقعات المطر", "How sure the rain forecasts are"))
    steps += [("official_warnings", "تحذيرات دائرة الأرصاد الجوية الرسمية",
               "Official warnings from the Jordan Meteorological Department"),
              ("find_exit", "أقرب مكان مرتفع يمكن المشي إليه من الوجهة", "The nearest high ground you can walk to"),
              ("AI risk assessment", "تقييم الخطر بالذكاء الاصطناعي من كل الأدلة",
               "AI risk assessment from all the evidence")]
    return [{"step": i, "tool": t, "why": ar, "why_en": en} for i, (t, ar, en) in enumerate(steps, start=1)]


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
        rec.note("risk", "trip risk", ("معلومات الرحلة ناقصة: " + "، ".join(missing),
                                       "Trip details are missing: " + ", ".join(missing)))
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
    rec.note("plan", "plan", ("، ".join(s["tool"] for s in plan), ", ".join(s["tool"] for s in plan)))

    # running_tools
    db.set_status(run_id, "running_tools")
    places = {}
    dest = _place(rec, trip.get("destination_point") or trip.get("destination") or trip["goal"], "destination",
                  ("تحديد مكان الوجهة على الخريطة", "Find the destination on the map"), label=trip.get("destination"))
    if dest is None:
        rec.note("risk", "trip risk", ("لم نتمكن من تحديد مكان الوجهة", "The destination could not be found on the map"))
        final = build_run(trip, rec.results, run_id=run_id, plan=plan)
        db.save_run(final | {"window": window}, trip_id, kind)
        return db.get_run(run_id)
    places["destination"] = dest
    d_lat, d_lon = dest[0], dest[1]

    start_place = _place(rec, trip.get("start_point"), "start", ("تحديد نقطة الانطلاق", "Find the start point")) if trip.get("start_point") else None
    check_points = [(d_lat, d_lon)]
    if start_place:
        places["start"] = start_place
        check_points.append((start_place[0], start_place[1]))
        routes = rec.call("road_routes", ("إيجاد الطرق من نقطة الانطلاق إلى الوجهة", "Find the roads from the start to the destination"),
                          road_routes,
                          (start_place[0], start_place[1]), (d_lat, d_lon))
        for r in routes["data"]["routes"] if routes["ok"] else []:
            rec.call(f"road_crossings:{r['id']}", (f"فحص الأودية على الطريق {r['id']}", f"Check the wadis on road {r['id']}"),
                     road_crossings,
                     latlon_points(r["line"]))

    rec.call("waterways_near", ("هل الوجهة داخل مجرى وادٍ أو بجانبه؟", "Is the destination in or next to a wadi channel?"),
             waterways_near, [(d_lat, d_lon)])
    basin = rec.call("upstream_basin", ("تحديد كل الأرض التي تصب مياهها في الوجهة",
                                      "Find all the land whose water drains to the destination"), upstream_basin,
                     d_lat, d_lon, samples=BASIN_SAMPLES)
    rain_points = [tuple(p) for p in basin["data"]["sample_points"]] if basin["ok"] else [(d_lat, d_lon)]

    if is_past:
        rec.call("rain_forecast", ("كمية المطر التي هطلت فعلاً فوق هذه الأرض في ذلك اليوم",
                                  "How much rain actually fell on this land that day"), rain_history,
                 rain_points, start.date())
    else:
        rec.call("rain_forecast", ("كمية المطر المتوقعة فوق هذه الأرض وقت الرحلة",
                                  "How much rain is expected on this land during the trip"), rain_forecast,
                 rain_points, start, end)
        if start.date() <= date.today() + timedelta(days=ENSEMBLE_MAX_DAYS):
            rec.call("rain_ensemble", ("مدى ثقة توقعات المطر", "How sure the rain forecasts are"), rain_ensemble, rain_points, start, end)
        else:
            rec.note("tool_result", "rain_ensemble", (f"لم يُفحص: الرحلة بعد أكثر من {ENSEMBLE_MAX_DAYS} أيام",
                      f"Not checked: the trip is more than {ENSEMBLE_MAX_DAYS} days away"),
                     tool="rain_ensemble", ok=None)

    rec.call("official_warnings", ("تحذيرات دائرة الأرصاد الجوية الرسمية",
                                  "Official warnings from the Jordan Meteorological Department"), official_warnings,
             check_points, start.isoformat(), end.isoformat())
    rec.call("find_exit", ("أقرب مكان مرتفع يمكن المشي إليه من الوجهة", "The nearest high ground you can walk to"),
             find_exit, d_lat, d_lon)

    # the AI decision (Gemini), then the options for the leader
    rec.note("tool_call", "AI risk assessment", ("تقييم الخطر بالذكاء الاصطناعي من كل الأدلة",
                                                 "AI risk assessment from all the evidence"), tool="gemini")
    started = time.monotonic()
    final = build_run(trip, rec.results, run_id=run_id, plan=plan, places=places)
    risk = final["risk"]
    rec.note("risk", "trip risk", (f"المستوى {risk['level']}: " + " | ".join(risk["reasons"]),
                                   f"Level {risk['level']}: " + " | ".join(risk.get("reasons_en") or risk["reasons"])),
             ms=round((time.monotonic() - started) * 1000), problem=risk.get("problem"))
    db.save_run(final | {"window": window}, trip_id, kind)
    rec.note("approval", "waiting for the leader", ("بانتظار قرار قائد الرحلة", "Waiting for the trip leader's decision"))
    return db.get_run(run_id)
