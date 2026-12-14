"""What happens AFTER the leader chooses an option (the human approval checkpoint).

Nothing here runs before a human decision is saved. In order:
1. save the decision (who chose what, when) and log it in the timeline
2. make the briefing PDF that records the decision
3. email it to the leader and the backup contact
4. move the run on: "scheduled" (the trip goes ahead and will be monitored) or "done" (cancelled),
   or start a new check for a new time ("delay")

A failing action (e.g. email down) is logged and the others still happen: the decision itself is
already saved, and the leader can still download the PDF from the page.
"""
from __future__ import annotations

import html
from datetime import datetime, timedelta
from typing import Any

from app import db
from app.actions.briefing_pdf import make_briefing_pdf
from app.actions.mailer import send_email
from app.tools.common import AMMAN

GOES_AHEAD = {"go", "change_route"}            # → "scheduled": the trip happens, monitoring will follow
ENDS = {"cancel", "complete_information"}       # → "done"
NEEDS_NEW_TIME = {"delay"}                      # → "done" for this run, and a new run for the new time
LEVEL_WORDS = {0: "معلومات غير كافية", 1: "منخفض", 2: "متوسط", 3: "مرتفع"}


def briefing_for(run: dict[str, Any], decision: dict[str, Any]) -> dict[str, Any]:
    """The `briefing` dict of the contract (section 4), filled from a run and its decision."""
    trip, risk = run.get("trip", {}), run.get("risk", {})
    start = datetime.fromisoformat(trip["departure"]) if trip.get("departure") else None
    window_end = (run.get("window") or {}).get("end")                 # arrival + 5 h, from the agent
    end = datetime.fromisoformat(window_end) if window_end else \
        (start + timedelta(hours=float(trip.get("duration_h") or 6)) if start else None)
    chosen = next((o for o in run.get("proposal", {}).get("options", []) if o["id"] == decision["option_id"]), {})
    exits = []
    for f in run.get("map", {}).get("exits", {}).get("features", []):
        p = f.get("properties", {})
        if f["geometry"]["type"] == "Point":
            exits.append({"segment": 1, "name": "أقرب مكان مرتفع", "climb_m": p.get("climb_m"),
                          "walk_min": p.get("walk_min"), "maps_link": p.get("maps_link")})
    basin = run.get("map", {}).get("basins", {}).get("properties", {})
    sources = sorted({f"{e['source']} {e['at'][:16]}" for e in run.get("events", []) if e.get("source")})
    return {
        "trip": {"title": trip.get("destination") or trip.get("goal"), "date": start.date().isoformat() if start else None,
                 "start": start.strftime("%H:%M") if start else None, "end": end.strftime("%H:%M") if end else None,
                 "group_size": trip.get("group_size"), "group_type": trip.get("group_type")},
        "level": risk.get("level"),
        "reasons": risk.get("reasons", []),
        "basin": {"area_km2": basin.get("area_km2")},
        "chosen_option": {k: chosen.get(k) for k in ("id", "label", "level", "extra_min")},
        "exits": exits,
        "decided_by": decision["decided_by"],
        "decided_at": decision["decided_at"],
        "sources": sources,
    }


def _email_html(run: dict[str, Any], decision: dict[str, Any], briefing: dict[str, Any]) -> str:
    level = briefing["level"]
    reasons = "".join(f"<li>{html.escape(r)}</li>" for r in briefing["reasons"])
    label = html.escape(str(briefing["chosen_option"].get("label") or decision["option_id"]))
    exit_link = next((x["maps_link"] for x in briefing["exits"] if x.get("maps_link")), None)
    exit_html = f'<p>أقرب مكان مرتفع: <a href="{html.escape(exit_link, quote=True)}">افتح في خرائط Google</a></p>' if exit_link else ""
    return f"""<div dir="rtl" style="font-family:Arial,sans-serif;font-size:15px;line-height:1.6">
<h2>تم اعتماد قرار الرحلة</h2>
<p><b>الرحلة:</b> {html.escape(str(briefing['trip']['title']))} · {html.escape(str(briefing['trip']['date']))}
من {html.escape(str(briefing['trip']['start']))}</p>
<p><b>تقييم الخطر:</b> المستوى {level} ({LEVEL_WORDS.get(level, '')})</p>
<ul>{reasons}</ul>
<p><b>القرار:</b> {label}</p>
{exit_html}
<p>الملخص الكامل مرفق بصيغة PDF.</p>
<p style="color:#666;font-size:13px">هذا التقييم يساعد على اتخاذ القرار ولا يضمن السلامة. اتبعوا دائماً تعليمات دائرة
الأرصاد الجوية والدفاع المدني، وفي حالة الطوارئ اتصلوا بالرقم 911.</p>
</div>"""


def act_on_decision(run_id: str, decision: dict[str, Any]) -> dict[str, Any]:
    """Carry out a decision that has ALREADY been checked by the API. Returns what happened."""
    saved = db.save_decision(run_id, decision)
    db.set_status(run_id, "acting")
    db.add_event(run_id, {"kind": "approval", "title": "leader decision",
                          "detail": f"{saved['option_id']} — {saved['decided_by']}", "option_id": saved["option_id"]})
    run = db.get_run(run_id)
    briefing = briefing_for(run, saved)
    outcome: dict[str, Any] = {"pdf": None, "email": None}

    pdf = make_briefing_pdf(briefing)
    if pdf["ok"]:
        outcome["pdf"] = pdf["data"]["path"]
        db.save_run({"run_id": run_id, **{k: v for k, v in run.items() if k not in ("events", "trip_id", "kind")},
                     "briefing_pdf": pdf["data"]["path"], "decision": saved}, run["trip_id"], run["kind"])
    db.add_event(run_id, {"kind": "action", "title": "make_briefing_pdf", "source": pdf.get("source"), "ok": pdf["ok"],
                          "detail": "تم إنشاء ملخص القرار (PDF)" if pdf["ok"] else "تعذّر إنشاء الملخص: " + pdf["error"],
                          "detail_en": "The decision summary (PDF) was made" if pdf["ok"]
                          else "The summary could not be made: " + pdf["error"]})

    recipients = run.get("proposal", {}).get("recipients") or []
    if recipients:
        mail = send_email(recipients, f"قرار الرحلة: {briefing['trip']['title']}", _email_html(run, saved, briefing),
                          [outcome["pdf"]] if outcome["pdf"] else [])
        outcome["email"] = mail["ok"]
        db.add_event(run_id, {"kind": "action", "title": "send_email", "source": mail.get("source"), "ok": mail["ok"],
                              "detail": f"أُرسل الملخص إلى {len(recipients)} مستلم" if mail["ok"]
                              else "تعذّر إرسال البريد: " + mail["error"],
                              "detail_en": f"The summary was emailed to {len(recipients)} recipient(s)" if mail["ok"]
                              else "The email could not be sent: " + mail["error"]})

    option = saved["option_id"]
    status = "scheduled" if option in GOES_AHEAD else "done"
    db.set_status(run_id, status)
    outcome["status"] = status
    return outcome
