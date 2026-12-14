"""Watching a trip after the leader approved it: statuses `scheduled` → `monitoring` → `done`.

What happens, in "trip time" (see the demo clock below):
1. When the run becomes `scheduled`, a first check is made. Its rain and warnings are the starting
   point ("baseline") that later checks are compared with.
2. Until 3 hours before departure: one check a day.
3. 3 hours before departure: the pre-departure check. Its result is emailed to the leader with three
   buttons: go ahead, delay, cancel. (Skipped when the decision itself was made less than 3 hours
   before departure: it would only repeat the check the leader just saw.)
4. At departure the status becomes `monitoring`, and the trip is checked every 30 minutes.
5. At the end of the trip the status becomes `done`.

A check is made with the real tools (rain over the upstream basin, JMD warnings for the destination
and the group's last known location). It is WORSE when an official warning about rain or floods
appears that covers the trip and was not there before, when the heaviest 3 hours of rain go up by
5 mm or more, or when the team added a TEST INPUT warning. Then the leader gets an alert email with a
"received" button. No answer within 5 minutes (1 minute with the demo clock): the same alert goes to
the backup contact.

The demo clock (DEMO_CLOCK=1 in .env): trip time runs 30 times faster than real time, starting just
before the pre-departure check, so the whole story fits in a few minutes for the judges. Only the
schedule is sped up: every check still asks the real services about the real trip times.

The monitor never asks the AI and never decides for the leader: it measures, compares, and tells people.
"""
from __future__ import annotations

import html
import math
import threading
import traceback
from datetime import datetime, timedelta
from typing import Any

from app import config, db
from app.actions.mailer import send_email
from app.tools.basins import upstream_basin
from app.tools.common import AMMAN
from app.tools.jmd import official_warnings
from app.tools.weather import rain_forecast

WATCHED = ("scheduled", "monitoring")
PRECHECK_BEFORE_H = 3            # the pre-departure check, hours before departure (trip time)
DAILY_CHECK_H = 24               # checks before that (trip time)
CHECK_EVERY_MIN = 30             # checks during the trip (trip time)
ESCALATE_AFTER_MIN = 5           # real minutes without "received" before the backup contact is told
ESCALATE_AFTER_MIN_DEMO = 1
DEMO_SPEED = 30                  # with the demo clock, 1 real minute = 30 trip minutes
RAIN_JUMP_MM = 5.0               # this much more rain in the heaviest 3 hours counts as worse
BASIN_SAMPLES = 20
DEFAULT_DURATION_H = 6
KEEP_CHECKS = 30                 # the last checks kept in the run (all of them are in the timeline)
TICK_S, TICK_S_DEMO = 20, 5      # how often the background thread looks at the watched trips

LOCK = threading.RLock()         # one change to a run's monitor at a time (thread + web requests)


# --- clocks ------------------------------------------------------------------------------------

def real_now() -> datetime:
    return datetime.now(AMMAN)


def _stamp() -> str:
    """Now, as text, from the monitor's clock (tests replace real_now to move time)."""
    return _iso(real_now())


def demo() -> bool:
    return config.flag("DEMO_CLOCK")


def _t(text: str) -> datetime:
    t = datetime.fromisoformat(text)
    return t if t.tzinfo else t.replace(tzinfo=AMMAN)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def trip_now(mon: dict[str, Any], now: datetime | None = None) -> datetime:
    """The time on the trip's clock: real time, or sped up by the demo clock."""
    clock = mon["clock"]
    elapsed = (now or real_now()) - _t(clock["real_start"])
    return _t(clock["trip_start"]) + elapsed * clock["speed"]


def window(run: dict[str, Any]) -> tuple[datetime, datetime]:
    """(departure, end of watching). The end comes from the run's window (arrival + 5 h, worked out by
    the agent from the driving time), moved later by "keep watching"."""
    trip = run["trip"]
    start = _t(trip["departure"])
    end = _t(run["window"]["end"]) if (run.get("window") or {}).get("end") else \
        start + timedelta(hours=float(trip.get("duration_h") or DEFAULT_DURATION_H))
    override = (run.get("monitor") or {}).get("end_override")
    return start, _t(override) if override else end


# --- reading and saving a run's monitor --------------------------------------------------------

def _save(run: dict[str, Any]) -> None:
    body = {k: v for k, v in run.items() if k not in ("events", "trip_id", "kind")}
    db.save_run(body, run["trip_id"], run["kind"])


def _event(run_id: str, title: str, ar: str, en: str, **extra) -> None:
    db.add_event(run_id, {"kind": "monitor", "title": title, "detail": ar, "detail_en": en, **extra})


def _destination(run: dict[str, Any]) -> tuple[float, float] | None:
    for f in (run.get("map") or {}).get("places", {}).get("features", []):
        if f.get("properties", {}).get("role") == "destination":
            lon, lat = f["geometry"]["coordinates"]
            return lat, lon
    return None


def _exit_link(run: dict[str, Any]) -> str | None:
    for f in (run.get("map") or {}).get("exits", {}).get("features", []):
        link = f.get("properties", {}).get("maps_link")
        if isinstance(link, str) and link.startswith("https://"):
            return link
    return None


def _links() -> tuple[str, str]:
    api = config.get("APP_BASE_URL", "http://localhost:8000").rstrip("/")
    page = config.get("FRONTEND_URL", "http://localhost:5173").rstrip("/")
    return api, page


# --- starting -----------------------------------------------------------------------------------

def start_watching(run_id: str) -> None:
    """Set up the monitor of a newly scheduled run, then make the first check (the baseline)."""
    with LOCK:
        run = db.get_run(run_id)
        if run is None or run["status"] not in WATCHED or run.get("monitor"):
            return
        dep, end = window(run)
        now = real_now()
        speed = DEMO_SPEED if demo() else 1
        # The demo clock starts 10 trip minutes before the pre-departure check (if that is still ahead).
        trip_start = max(now, dep - timedelta(hours=PRECHECK_BEFORE_H, minutes=10)) if speed > 1 else now
        run["monitor"] = {
            "clock": {"speed": speed, "real_start": _iso(now), "trip_start": _iso(trip_start)},
            "precheck": {"skipped": trip_start >= dep - timedelta(hours=PRECHECK_BEFORE_H),
                         "sent_at": None, "answer": None, "answered_at": None},
            "baseline": None, "seen_warnings": [], "checks": [], "alerts": [], "test_warnings": [],
            "location": None, "last_check_trip": None,
        }
        _save(run)
    if speed > 1:
        _event(run_id, "monitoring started", f"بدأت المراقبة بساعة العرض: كل دقيقة حقيقية = {speed} دقيقة من وقت الرحلة",
               f"Monitoring started with the demo clock: 1 real minute = {speed} trip minutes")
    else:
        _event(run_id, "monitoring started", "بدأت مراقبة الرحلة", "Trip monitoring started")
    if trip_start >= end:
        finish(run_id, "وقت الرحلة انتهى، لا يوجد ما يُراقب", "The trip time has passed, nothing to monitor")
        return
    check(run_id, "first")


def finish(run_id: str, ar: str, en: str) -> None:
    db.set_status(run_id, "done")
    _event(run_id, "monitoring ended", ar, en)


# --- one check -----------------------------------------------------------------------------------

def _measure(run: dict[str, Any], mon: dict[str, Any], t_now: datetime) -> dict[str, Any]:
    """Ask the real services about the rest of the trip. Returns the raw tool results."""
    dest = _destination(run)
    if dest is None:
        return {"problem": "the destination is not on the run's map"}
    points = [dest]
    loc = mon.get("location")
    if loc:
        points.append((loc["lat"], loc["lon"]))
    dep, end = window(run)
    start = max(t_now, dep)
    end = max(end, start + timedelta(hours=3))           # at least one 3-hour window of rain
    basin = upstream_basin(dest[0], dest[1], samples=BASIN_SAMPLES)
    rain_points = [tuple(p) for p in basin["data"]["sample_points"]] if basin["ok"] else [dest]
    rain_points += points[1:]
    return {"rain": rain_forecast(rain_points, start, end),
            "warnings": official_warnings(points, _iso(start), _iso(end))}


def _findings(measured: dict[str, Any], mon: dict[str, Any]) -> dict[str, Any]:
    """Compare one check with the baseline. Pure (no services, no saving): easy to test."""
    f: dict[str, Any] = {"problems": [], "max_3h_mm": None, "total_mm": None, "warnings_here": [],
                         "new_warnings": [], "rain_up": False, "tests": [], "worse": False, "base_mm": None}
    if measured.get("problem"):
        f["problems"].append(measured["problem"])
    rain, warns = measured.get("rain") or {}, measured.get("warnings") or {}
    if rain.get("ok"):
        f["max_3h_mm"], f["total_mm"] = rain["data"].get("max_3h_mm"), rain["data"].get("total_mm")
    elif rain:
        f["problems"].append("rain: " + str(rain.get("error")))
    if warns.get("ok"):
        here = [w for w in warns["data"]["warnings"]
                if w.get("covers_points") is not False and (w.get("mentions_rain") or w.get("mentions_flood"))]
        f["warnings_here"] = [{"title": w.get("title"), "area_text": w.get("area_text"), "cap_url": w.get("cap_url")}
                              for w in here]
        f["new_warnings"] = [w for w in f["warnings_here"] if w["cap_url"] not in mon["seen_warnings"]]
    elif warns:
        f["problems"].append("warnings: " + str(warns.get("error")))
    f["tests"] = [t for t in mon["test_warnings"] if not t.get("alerted")]

    base = mon.get("baseline")
    if base is None:                                     # the first check is the starting point, not news
        f["new_warnings"] = []
    else:
        f["base_mm"] = base.get("max_3h_mm")
        if f["max_3h_mm"] is not None and f["base_mm"] is not None:
            f["rain_up"] = f["max_3h_mm"] >= f["base_mm"] + RAIN_JUMP_MM
    f["worse"] = bool(f["new_warnings"] or f["rain_up"] or f["tests"])
    return f


def _lines(f: dict[str, Any]) -> tuple[list[str], list[str]]:
    """What a check found, as lines in Arabic and English."""
    ar, en = [], []
    if f["max_3h_mm"] is not None:
        ar.append(f"أقصى مطر متوقع خلال 3 ساعات فوق الأرض التي تصب في الوجهة: {f['max_3h_mm']} ملم")
        en.append(f"Heaviest rain expected in 3 hours over the land draining to the destination: {f['max_3h_mm']} mm")
    if f["rain_up"]:
        ar.append(f"ارتفع المطر المتوقع من {f['base_mm']} إلى {f['max_3h_mm']} ملم خلال 3 ساعات")
        en.append(f"Expected rain went up from {f['base_mm']} to {f['max_3h_mm']} mm in 3 hours")
    ar.append(f"تحذيرات رسمية عن المطر أو السيول تشمل الرحلة: {len(f['warnings_here'])}")
    en.append(f"Official warnings about rain or floods covering the trip: {len(f['warnings_here'])}")
    for w in f["new_warnings"]:
        ar.append(f"تحذير رسمي جديد من دائرة الأرصاد الجوية: {w['title']}")
        en.append(f"New official warning from the Jordan Meteorological Department: {w['title']}")
    for t in f["tests"]:
        ar.append(f"[TEST INPUT] تحذير تجريبي أدخله الفريق للعرض (ليس تحذيراً رسمياً): {t['text']}")
        en.append(f"[TEST INPUT] A test warning added by the team for the demo (not an official warning): {t['text']}")
    for p in f["problems"]:
        ar.append(f"تعذّر جزء من الفحص: {p}")
        en.append(f"Part of the check failed: {p}")
    return ar, en


def check(run_id: str, reason: str) -> dict[str, Any] | None:
    """Measure now, compare, save, log, and alert the leader if it got worse. Returns the findings."""
    run = db.get_run(run_id)
    if run is None or run["status"] not in WATCHED or not run.get("monitor"):
        return None
    t_now = trip_now(run["monitor"])
    measured = _measure(run, run["monitor"], t_now)          # slow (internet): outside the lock

    with LOCK:
        run = db.get_run(run_id)
        if run is None or run["status"] not in WATCHED:
            return None
        mon = run["monitor"]
        f = _findings(measured, mon)
        base = mon.get("baseline")
        ar, en = _lines(f)
        if base is None or f["rain_up"] or (base.get("max_3h_mm") is None and f["max_3h_mm"] is not None):
            mon["baseline"] = {"max_3h_mm": f["max_3h_mm"]}
        mon["seen_warnings"] = sorted(set(mon["seen_warnings"]) | {w["cap_url"] for w in f["warnings_here"]})
        for t in mon["test_warnings"]:
            t["alerted"] = True
        mon["last_check_trip"] = _iso(t_now)
        mon["checks"] = (mon["checks"] + [{"at": _stamp(), "trip_time": _iso(t_now), "reason": reason,
                                           "max_3h_mm": f["max_3h_mm"], "warnings_here": len(f["warnings_here"]),
                                           "worse": f["worse"], "problems": f["problems"]}])[-KEEP_CHECKS:]
        _save(run)
    title = {"first": "baseline check", "precheck": "pre-departure check"}.get(reason, "monitoring check")
    _event(run_id, title, " · ".join(ar), " · ".join(en), worse=f["worse"], trip_time=_iso(t_now),
           ok=not f["problems"])
    if f["worse"] and reason != "precheck":                 # the pre-departure email carries its own news
        alert(run_id, f)
    return f


# --- emails ----------------------------------------------------------------------------------------

def _wrap(body: str) -> str:
    return (f'<div dir="rtl" style="font-family:Arial,sans-serif;font-size:15px;line-height:1.6">{body}'
            '<p style="color:#666;font-size:13px">هذه المتابعة تساعد على اتخاذ القرار ولا تضمن السلامة. '
            'اتبعوا دائماً تعليمات دائرة الأرصاد الجوية والدفاع المدني.</p></div>')


def _button(url: str, text: str, colour: str) -> str:
    return (f'<a href="{html.escape(url, quote=True)}" style="display:inline-block;margin:4px;padding:10px 18px;'
            f'background:{colour};color:#fff;border-radius:8px;text-decoration:none">{html.escape(text)}</a>')


def _title(run: dict[str, Any]) -> str:
    trip = run["trip"]
    return str(trip.get("destination") or trip.get("goal"))


def _new_alert(run_id: str, f: dict[str, Any]) -> tuple[int, str]:
    """Record an alert (waiting for "received") and make the secret for its button. Returns (number, token)."""
    with LOCK:
        run = db.get_run(run_id)
        mon = run["monitor"]
        n = len(mon["alerts"]) + 1
        token = db.new_token(run_id, f"ack:{n}", valid_hours=24)
        ar, en = _lines(f)
        mon["alerts"].append({"n": n, "at": _stamp(), "trip_time": mon["last_check_trip"], "test": bool(f["tests"]),
                              "lines": ar, "lines_en": en, "sent": None, "acked_at": None, "acked_by": None,
                              "escalated_at": None, "escalated_to_backup": None})
        _save(run)
    return n, token


def _sent(run_id: str, n: int, mail: dict[str, Any], what_ar: str, what_en: str) -> None:
    _mark(run_id, n, sent=mail["ok"])
    if mail["ok"]:
        _event(run_id, "alert sent", f"أُرسل تنبيه رقم {n} إلى قائد الرحلة ({what_ar})",
               f"Alert {n} was emailed to the trip leader ({what_en})", ok=True, source=mail.get("source"))
    else:
        _event(run_id, "alert sent", f"تعذّر إرسال التنبيه رقم {n}: {mail['error']}",
               f"Alert {n} could not be emailed: {mail['error']}", ok=False, source=mail.get("source"))


def alert(run_id: str, f: dict[str, Any]) -> None:
    """Email the leader what got worse, with a "received" button. The escalation waits for that button."""
    n, token = _new_alert(run_id, f)
    run = db.get_run(run_id)
    test = bool(f["tests"])
    ar, _ = _lines(f)
    api, page = _links()
    exit_link = _exit_link(run)
    body = (f"<h2>{'[TEST INPUT] ' if test else ''}تنبيه: تغيّر الوضع في رحلة {html.escape(_title(run))}</h2>"
            + "<ul>" + "".join(f"<li>{html.escape(x)}</li>" for x in ar) + "</ul>"
            + (f'<p>أقرب مكان مرتفع: <a href="{html.escape(exit_link, quote=True)}">افتح في خرائط Google</a></p>'
               if exit_link else "")
            + "<p>اضغط الزر ليعرف النظام أنك استلمت التنبيه. إن لم يُضغط خلال دقائق يُرسل التنبيه إلى جهة الاتصال الاحتياطية.</p>"
            + _button(f"{api}/ack/{token}", "تم الاستلام", "#2563eb")
            + _button(f"{page}/runs/{run_id}", "فتح صفحة الرحلة", "#475569")
            + "<p>إن كانت الرحلة قد انتهت وغادرت المجموعة منطقة الأودية، اضغط هنا لإيقاف المتابعة:</p>"
            + _end_button(run_id))
    subject = f"{'[TEST INPUT] ' if test else ''}تنبيه رحلة: {_title(run)}"
    mail = send_email([run["trip"]["leader_email"]], subject, _wrap(body))
    _sent(run_id, n, mail, "تغيّر الوضع", "the situation changed")


def _mark(run_id: str, n: int, **changes) -> dict[str, Any] | None:
    with LOCK:
        run = db.get_run(run_id)
        found = next((a for a in run["monitor"]["alerts"] if a["n"] == n), None)
        if found is not None:
            found.update(changes)
            _save(run)
        return found


def escalate(run_id: str) -> None:
    """Alerts without "received" after a few real minutes go to the backup contact (once each)."""
    run = db.get_run(run_id)
    wait = timedelta(minutes=ESCALATE_AFTER_MIN_DEMO if run["monitor"]["clock"]["speed"] > 1 else ESCALATE_AFTER_MIN)
    for a in run["monitor"]["alerts"]:
        if a["acked_at"] or a["escalated_at"] or real_now() - _t(a["at"]) < wait:
            continue
        backup = run["trip"].get("backup_email")
        if not backup:
            _mark(run_id, a["n"], escalated_at=_stamp(), escalated_to_backup=False)
            _event(run_id, "escalation", f"لم يؤكد القائد استلام التنبيه {a['n']}، ولا توجد جهة اتصال احتياطية",
                   f"The leader did not confirm alert {a['n']}, and there is no backup contact", ok=False)
            continue
        _, page = _links()
        body = (f"<h2>{'[TEST INPUT] ' if a['test'] else ''}تنبيه لم يؤكد قائد الرحلة استلامه: {html.escape(_title(run))}</h2>"
                "<p>تصلك هذه الرسالة لأنك جهة الاتصال الاحتياطية لهذه الرحلة، ولم يضغط القائد زر الاستلام.</p>"
                + "<ul>" + "".join(f"<li>{html.escape(x)}</li>" for x in a["lines"]) + "</ul>"
                + _button(f"{page}/runs/{run_id}", "فتح صفحة الرحلة", "#475569"))
        mail = send_email([backup], f"{'[TEST INPUT] ' if a['test'] else ''}تنبيه لم يُستلم: {_title(run)}", _wrap(body))
        _mark(run_id, a["n"], escalated_at=_stamp(), escalated_to_backup=mail["ok"])
        if mail["ok"]:
            _event(run_id, "escalation", f"لم يؤكد القائد استلام التنبيه {a['n']}، فأُرسل إلى جهة الاتصال الاحتياطية",
                   f"The leader did not confirm alert {a['n']}, so it was sent to the backup contact", ok=True)
        else:
            _event(run_id, "escalation", f"تعذّر إرسال التنبيه {a['n']} إلى جهة الاتصال الاحتياطية: {mail['error']}",
                   f"Alert {a['n']} could not be sent to the backup contact: {mail['error']}", ok=False)


def precheck(run_id: str) -> None:
    """The pre-departure check, emailed to the leader with three buttons."""
    f = check(run_id, "precheck")
    if f is None:
        return
    token = db.new_token(run_id, "precheck", valid_hours=48)
    alert_n, ack = _new_alert(run_id, f) if f["worse"] else (None, None)    # worse news must reach someone
    with LOCK:
        run = db.get_run(run_id)
        run["monitor"]["precheck"]["sent_at"] = _stamp()
        run["monitor"]["precheck"]["worse"] = f["worse"]
        _save(run)
    ar, _ = _lines(f)
    api, page = _links()
    news = ("<p><b>تغيّر الوضع منذ موافقتك على الخطة.</b> اضغط «تم الاستلام» ليعرف النظام أنك قرأت هذا، "
            "وإلا يُرسل إلى جهة الاتصال الاحتياطية.</p>" + _button(f"{api}/ack/{ack}", "تم الاستلام", "#2563eb")
            if f["worse"] else "<p>لم يظهر تغيّر مهم منذ موافقتك على الخطة.</p>")
    body = (f"<h2>{'[TEST INPUT] ' if f['tests'] else ''}فحص ما قبل الانطلاق: {html.escape(_title(run))}</h2>"
            + news + "<ul>" + "".join(f"<li>{html.escape(x)}</li>" for x in ar) + "</ul>"
            + "<p>هل تستمر الرحلة؟</p>"
            + _button(f"{api}/precheck/{token}/go", "نعم، الرحلة مستمرة", "#16a34a")
            + _button(f"{api}/precheck/{token}/delay", "تأجيل الرحلة", "#d97706")
            + _button(f"{api}/precheck/{token}/cancel", "إلغاء الرحلة", "#dc2626")
            + _button(f"{page}/runs/{run_id}", "فتح صفحة الرحلة", "#475569"))
    mail = send_email([run["trip"]["leader_email"]], f"فحص ما قبل الانطلاق: {_title(run)}", _wrap(body))
    if alert_n:
        _sent(run_id, alert_n, mail, "مع فحص ما قبل الانطلاق", "with the pre-departure check")
    if mail["ok"]:
        _event(run_id, "pre-departure email", "أُرسل فحص ما قبل الانطلاق إلى القائد مع أزرار: استمرار، تأجيل، إلغاء",
               "The pre-departure check was emailed to the leader with buttons: go, delay, cancel", ok=True)
    else:
        _event(run_id, "pre-departure email", f"تعذّر إرسال فحص ما قبل الانطلاق: {mail['error']}",
               f"The pre-departure email could not be sent: {mail['error']}", ok=False)


# --- answers from people (email buttons and the run page) -------------------------------------------

DELAY_OPTIONS = [
    {"id": "delay", "label": "تأجيل الرحلة", "label_en": "Delay the trip",
     "why": "اختر موعداً جديداً؛ سيُفحص الموعد الجديد من البداية.", "why_en": "Pick a new time; it will be checked from the start.",
     "level": None, "extra_min": 0},
    {"id": "cancel", "label": "إلغاء الرحلة", "label_en": "Cancel the trip",
     "why": "لا يتعرض أحد لأي خطر من السيول.", "why_en": "Nobody is exposed to any flood risk.", "level": None, "extra_min": 0},
]


def answer_precheck(run_id: str, choice: str, via: str) -> dict[str, Any]:
    """go / delay / cancel from the pre-departure email. Returns {ok, message, message_en, then}."""
    with LOCK:
        run = db.get_run(run_id)
        if run is None or run["status"] not in WATCHED or not run.get("monitor"):
            return {"ok": False, "message": "هذه الرحلة لم تعد قيد المتابعة.", "message_en": "This trip is no longer being watched."}
        pre = run["monitor"]["precheck"]
        if pre.get("answer"):
            return {"ok": pre["answer"] == choice, "then": pre["answer"],
                    "message": "سُجّل جواب على هذا الفحص من قبل.", "message_en": "This check was already answered."}
        if choice == "delay" and run["status"] != "scheduled":
            return {"ok": False, "message": "بدأت الرحلة، لا يمكن تأجيلها الآن.", "message_en": "The trip has started; it cannot be delayed now."}
        pre.update(answer=choice, answered_at=_stamp(), answered_via=via)
        if choice == "delay":                                # the leader picks the new time on the run page
            run["proposal"] = (run.get("proposal") or {}) | {
                "options": DELAY_OPTIONS, "message": "طلبت تأجيل الرحلة في فحص ما قبل الانطلاق. اختر الموعد الجديد.",
                "message_en": "You asked to delay the trip at the pre-departure check. Choose the new time."}
            run["status"] = "awaiting_approval"
        _save(run)
    leader = run["trip"]["leader_email"]
    if choice == "go":
        _event(run_id, "pre-departure answer", "أكد القائد استمرار الرحلة", "The leader confirmed the trip goes ahead",
               option_id="go")
        return {"ok": True, "then": "go", "message": "شكراً، تستمر المتابعة.", "message_en": "Thank you, monitoring continues."}
    if choice == "cancel":
        db.save_decision(run_id, {"option_id": "cancel", "decided_by": leader, "message": f"pre-departure check ({via})"})
        _event(run_id, "pre-departure answer", "ألغى القائد الرحلة", "The leader cancelled the trip", option_id="cancel")
        finish(run_id, "انتهت المراقبة لأن الرحلة أُلغيت", "Monitoring ended because the trip was cancelled")
        return {"ok": True, "then": "cancel", "message": "تم إلغاء الرحلة.", "message_en": "The trip was cancelled."}
    _event(run_id, "pre-departure answer", "طلب القائد تأجيل الرحلة؛ ينتظر النظام الموعد الجديد",
           "The leader asked to delay the trip; waiting for the new time", option_id="delay")
    return {"ok": True, "then": "delay", "message": "افتح صفحة الرحلة واختر الموعد الجديد.",
            "message_en": "Open the trip page and choose the new time."}


def acknowledge(run_id: str, n: int, via: str) -> dict[str, Any] | None:
    """The "received" button. Returns the alert, or None if there is no such alert."""
    with LOCK:
        run = db.get_run(run_id)
        a = next((a for a in ((run or {}).get("monitor") or {}).get("alerts", []) if a["n"] == n), None)
        if a is None:
            return None
        if a["acked_at"]:
            return a
        a.update(acked_at=_stamp(), acked_by=via)
        _save(run)
    _event(run_id, "alert received", f"أكد القائد استلام التنبيه {n}", f"The leader confirmed receiving alert {n}")
    return a


def end_trip(run_id: str, via: str) -> dict[str, Any]:
    """"The trip is over and we left the wadi area": stop all checks and alerts. Returns {ok, message, message_en}."""
    with LOCK:
        run = db.get_run(run_id)
        if run is None or run["status"] not in WATCHED or not run.get("monitor"):
            return {"ok": False, "message": "هذه الرحلة لم تعد قيد المتابعة.", "message_en": "This trip is no longer being watched."}
        run["monitor"]["ended"] = {"at": _stamp(), "via": via}
        _save(run)
    finish(run_id, f"أعلن القائد انتهاء الرحلة ومغادرة منطقة الأودية ({via})؛ توقفت الفحوص والتنبيهات",
           f"The leader said the trip is over and the group left the wadi area ({via}); checks and alerts stopped")
    return {"ok": True, "message": "سُجّل انتهاء الرحلة وتوقفت المراقبة.", "message_en": "The end of the trip was recorded and monitoring stopped."}


def _end_button(run_id: str) -> str:
    """The "trip over" button inside emails (a secret link, like "received")."""
    api, _ = _links()
    token = db.new_token(run_id, "end", valid_hours=48)
    return _button(f"{api}/end/{token}", "انتهت الرحلة وغادرنا منطقة الأودية", "#16a34a")


MOVED_M = 500        # a location this far from the last one is news: it gets its own check straight away


def _metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    rad = math.pi / 180
    x = (b[1] - a[1]) * rad * math.cos((a[0] + b[0]) / 2 * rad)
    return math.hypot(x, (b[0] - a[0]) * rad) * 6371000


def set_location(run_id: str, lat: float, lon: float, source: str) -> bool:
    """Save the group's location. Returns True when it is the first one or the group moved MOVED_M:
    then it is worth a check straight away. Otherwise the next regular check uses it."""
    with LOCK:
        run = db.get_run(run_id)
        before = run["monitor"].get("location")
        moved = before is None or _metres((before["lat"], before["lon"]), (lat, lon)) >= MOVED_M
        run["monitor"]["location"] = {"lat": round(lat, 5), "lon": round(lon, 5), "source": source, "at": _stamp()}
        _save(run)
    if moved:
        _event(run_id, "location", f"وصل موقع جديد للمجموعة ({source})؛ يُفحص الآن",
               f"A new location of the group arrived ({source}); checking it now")
    _arrived_or_left(run_id, (lat, lon))
    return moved


AT_DESTINATION_M = 1000     # this close to the destination = the group is at the wadi
LEFT_AREA_M = 3000          # this far again AFTER being there = the group left the wadi area


def _arrived_or_left(run_id: str, here: tuple[float, float]) -> None:
    """Reaching the destination is when the danger starts, so it only gets noted. Being far away again
    after that means the group left the wadi area: monitoring stops (and the leader is told)."""
    with LOCK:
        run = db.get_run(run_id)
        dest = _destination(run)
        if dest is None or run["status"] not in WATCHED:
            return
        mon, away = run["monitor"], _metres(dest, here)
        if not mon.get("reached_at") and away <= AT_DESTINATION_M:
            mon["reached_at"] = _stamp()
            _save(run)
            _event(run_id, "reached destination", "وصلت المجموعة إلى الوجهة حسب موقعها؛ تستمر المراقبة",
                   "The group's location shows it reached the destination; monitoring continues")
            return
        left = bool(mon.get("reached_at")) and away >= LEFT_AREA_M
    if left:
        stop_watching(run_id, "location")


def stop_watching(run_id: str, why: str) -> None:
    """End monitoring by itself: the time limit passed, or the location shows the group left the area.
    The leader is emailed, with the trip page where "still here, keep watching" restarts it."""
    with LOCK:
        run = db.get_run(run_id)
        if run is None or run["status"] not in WATCHED:
            return
        run["monitor"]["ended"] = {"at": _stamp(), "via": why}
        _save(run)
    if why == "location":
        ar, en = ("يُظهر موقع المجموعة أنها غادرت منطقة الأودية؛ توقفت المراقبة",
                  "The group's location shows it left the wadi area; monitoring stopped")
    else:
        ar, en = ("انتهى الوقت المخطط للمراقبة (5 ساعات بعد الوصول)؛ توقفت المراقبة",
                  "The planned watching time is over (5 hours after arrival); monitoring stopped")
    finish(run_id, ar, en)
    _, page = _links()
    body = (f"<h2>توقفت متابعة رحلة {html.escape(_title(run))}</h2><p>{html.escape(ar)}.</p>"
            "<p>إذا كانت المجموعة ما زالت في منطقة الأودية، افتح صفحة الرحلة واضغط «ما زلنا هنا، استمر في المراقبة».</p>"
            + _button(f"{page}/runs/{run_id}", "فتح صفحة الرحلة", "#475569"))
    mail = send_email([run["trip"]["leader_email"]], f"توقفت متابعة الرحلة: {_title(run)}", _wrap(body))
    _event(run_id, "monitoring ended", "أُبلغ القائد بالبريد" if mail["ok"] else f"تعذّر إبلاغ القائد: {mail['error']}",
           "The leader was told by email" if mail["ok"] else f"The leader could not be emailed: {mail['error']}", ok=mail["ok"])


KEEP_WATCHING_H = 3


def keep_watching(run_id: str) -> dict[str, Any]:
    """"We are still here": restart monitoring for KEEP_WATCHING_H more hours (only after it stopped by itself)."""
    with LOCK:
        run = db.get_run(run_id)
        mon = (run or {}).get("monitor") or {}
        if run is None or run["status"] != "done" or (mon.get("ended") or {}).get("via") not in ("time_limit", "location"):
            return {"ok": False, "message": "لا يمكن استئناف المراقبة لهذه الرحلة.", "message_en": "Monitoring cannot be restarted for this trip."}
        t = trip_now(mon)
        dep, end = window(run)
        mon["end_override"] = _iso(max(t, end) + timedelta(hours=KEEP_WATCHING_H))
        mon["reached_at"] = None                             # they must reach and leave again to end it by location
        mon["ended"] = None
        run["status"] = "monitoring" if t >= dep else "scheduled"
        _save(run)
    _event(run_id, "keep watching", f"طلب القائد استمرار المراقبة {KEEP_WATCHING_H} ساعات أخرى",
           f"The leader asked to keep watching for {KEEP_WATCHING_H} more hours")
    return {"ok": True, "message": "تستمر المراقبة.", "message_en": "Monitoring continues."}


def add_test_warning(run_id: str, text: str) -> None:
    with LOCK:
        run = db.get_run(run_id)
        run["monitor"]["test_warnings"].append({"text": text, "at": _stamp(), "alerted": False})
        _save(run)
    _event(run_id, "TEST INPUT warning", f"[TEST INPUT] أدخل الفريق تحذيراً تجريبياً للعرض: {text}",
           f"[TEST INPUT] The team added a test warning for the demo: {text}", test=True)


# --- the schedule -------------------------------------------------------------------------------------

def step(run_id: str, check_now: bool = False) -> None:
    """Do whatever is due for one watched run."""
    run = db.get_run(run_id)
    if run is None or run["status"] not in WATCHED:
        return
    mon = run.get("monitor")
    if mon is None:
        start_watching(run_id)
        return
    escalate(run_id)
    t = trip_now(mon)
    dep, end = window(run)
    if t >= end:
        stop_watching(run_id, "time_limit")
        return
    if run["status"] == "scheduled" and t >= dep:
        db.set_status(run_id, "monitoring")
        _event(run_id, "trip started", f"بدأت الرحلة؛ فحص كل {CHECK_EVERY_MIN} دقيقة",
               f"The trip started; checking every {CHECK_EVERY_MIN} minutes")
        check(run_id, "monitor")
        return
    pre = mon["precheck"]
    if t < dep and not pre["skipped"] and not pre["sent_at"] and t >= dep - timedelta(hours=PRECHECK_BEFORE_H):
        precheck(run_id)
        return
    every = timedelta(minutes=CHECK_EVERY_MIN) if t >= dep else timedelta(hours=DAILY_CHECK_H)
    last = mon.get("last_check_trip")
    if check_now or last is None or t >= _t(last) + every:
        check(run_id, "now" if check_now else "monitor" if t >= dep else "daily")


def tick() -> None:
    """One look at every watched run. A crash in one run is logged there and the others still run.
    The same thread also asks the AI again for runs where Google was busy (agent/loop.retry_due)."""
    from app.agent.loop import retry_due                 # imported here: loop is the bigger module
    try:
        retry_due()
    except Exception:
        traceback.print_exc()
    for row in db.runs_with_status("scheduled") + db.runs_with_status("monitoring"):
        try:
            step(row["run_id"])
        except Exception as e:
            db.add_event(row["run_id"], {"kind": "error", "title": "monitor error", "detail": f"{type(e).__name__}: {e}",
                                         "trace": traceback.format_exc()[-1500:]})


def start_background() -> threading.Event:
    """Start the thread that calls tick() every few seconds. Set the returned Event to stop it."""
    stop = threading.Event()

    def loop():
        while not stop.wait(TICK_S_DEMO if demo() else TICK_S):
            try:
                tick()
            except Exception:                            # e.g. the database is briefly unreachable: try next time
                traceback.print_exc()

    threading.Thread(target=loop, name="trip-monitor", daemon=True).start()
    return stop
