"""Build a trip run from trip details and tool results  """

from typing import Any
from uuid import uuid4

from app.agent.decision import decide_risk


def _option(option_id: str, label: tuple[str, str], why: tuple[str, str], level) -> dict[str, Any]:
    # label and why are (Arabic, English). The Arabic stays in "label"/"why" (used by the PDF and the
    # email); the English copy is for the English page.
    # "level" is the risk AFTER this choice. It is only filled when the tools have checked it
    # (e.g. "go" keeps today's checked level); otherwise None until the agent re-checks it.
    return {"id": option_id, "label": label[0], "label_en": label[1], "why": why[0], "why_en": why[1],
            "level": level, "extra_min": 0}


# Level 0 has several causes; each needs a different next step (see decision._level_zero).
FIX_THE_TRIP = {"no_place", "missing_details", "too_far"}   # trying again would fail the same way
LEVEL_ZERO_MESSAGES = {
    "ai_busy": ("خدمة الذكاء الاصطناعي من Google مشغولة الآن، وهذا مؤقت عادةً. أعد الفحص بعد دقيقة.",
                "Google's AI service is busy right now; this is usually temporary. Try the check again in a minute."),
    "ai_failed": ("تعذّر الحصول على تقييم الذكاء الاصطناعي. أعد الفحص.",
                  "The AI assessment could not be obtained. Try the check again."),
    "missing_sources": ("تعذّر الوصول إلى بعض مصادر البيانات الأساسية، لذلك لا يمكن الحكم على الخطر. أعد الفحص.",
                        "Some essential data sources could not be reached, so the risk cannot be judged. Try the check again."),
    "ai_unsure": ("الأدلة غير كافية أو متعارضة، فلم يحكم الذكاء الاصطناعي على الخطر. اقرأ الأسباب واختر.",
                  "The evidence is not enough or conflicts, so the AI did not judge the risk. Read the reasons and choose."),
    "no_place": ("لم نتمكن من تحديد مكان الوجهة. سجّل الرحلة مرة أخرى وحدّد المكان على الخريطة.",
                 "The destination could not be found. Register the trip again and pin the place on the map."),
    "too_far": ("الرحلة بعد أكثر من 15 يوماً، وتوقعات المطر لا تصل إلى ذلك اليوم. سجّل الرحلة مرة أخرى قبلها بـ 15 يوماً أو أقل.",
                "The trip is more than 15 days away, and rain forecasts don't reach that day yet. Register it again 15 days or less before the trip."),
    "missing_details": ("لا تتوفر معلومات كافية لتقييم هذه الرحلة. أكمل المعلومات الناقصة قبل اتخاذ القرار.",
                        "There is not enough information to assess this trip. Complete the missing information first."),
}


def _make_options(level: int, cause: str | None = None, better_route: bool = False) -> list[dict[str, Any]]:
    cancel = _option("cancel", ("إلغاء الرحلة", "Cancel the trip"),
                     ("لا يتعرض أحد لأي خطر من السيول.", "Nobody is exposed to any flood risk."), None)
    if level == 0:
        if cause in FIX_THE_TRIP:
            fix = _option("complete_information", ("تصحيح معلومات الرحلة", "Fix the trip details"),
                          ("سجّل الرحلة مرة أخرى بالمعلومات الصحيحة؛ ستُفحص من البداية.",
                           "Register the trip again with the right details; it will be checked from the start."), None)
            return [fix, cancel]
        retry = _option("retry", ("إعادة الفحص الآن", "Try the check again"),
                        ("يعيد الوكيل جمع كل المعلومات وتقييمها في فحص جديد.",
                         "The agent gathers and assesses everything again in a new check."), None)
        return [retry, cancel]
    if level == 1:
        return [
            _option("go", ("اعتماد الخطة كما هي", "Approve the plan as it is"),
                    ("التقييم الحالي منخفض الخطر، مع متابعة الطقس حتى موعد الرحلة.",
                     "The current assessment is low risk; the weather keeps being watched until the trip."), 1),
            cancel,
        ]
    if level == 2:
        return [
            _option("delay", ("تأجيل الرحلة", "Delay the trip"),
                    ("قد يقل الخطر في وقت لاحق؛ سيعاد الفحص للموعد الجديد.",
                     "The risk may be lower later; the new time will be checked again."), None),
            *([_route_option(better_route)] if better_route else []),
            cancel,
            _go_anyway(2),
        ]
    return [
        cancel,
        _option("delay", ("تأجيل الرحلة", "Delay the trip"),
                ("الخطر مرتفع في الموعد الحالي؛ سيعاد الفحص للموعد الجديد.",
                 "The risk is high at the current time; the new time will be checked again."), None),
        *([_route_option(better_route)] if better_route else []),
        _go_anyway(3),
    ]


def _go_anyway(level: int) -> dict[str, Any]:
    """The leader may still decide to go as planned at medium or high risk (the team's choice). It is offered
    last and says plainly that the risk stays; the trip is then watched like any other."""
    word = ("متوسط", "medium") if level == 2 else ("مرتفع", "high")
    return _option("go", ("المتابعة رغم الخطر", "Go ahead anyway"),
                   (f"الخطر {word[0]} ولن يتغير بهذا الاختيار. تستمر الرحلة كما خُطط لها، مع متابعة الطقس والتحذيرات وإرسال التنبيهات.",
                    f"The risk is {word[1]} and stays {word[1]} with this choice. The trip goes ahead as planned; the weather and "
                    f"warnings keep being watched and alerts are sent."), level)


def better_routes(tool_results: dict[str, Any]) -> dict[str, Any] | None:
    """Other roads that cross FEWER wadis than the fastest one (all counted in the first check).
    None when there is no such road, or when a road's wadis could not be counted (no guessing)."""
    routes = _data(tool_results, "road_routes").get("routes", [])
    counts = {}
    for r in routes:
        found = _data(tool_results, f"road_crossings:{r['id']}")
        if not isinstance(found.get("crossings"), list):
            return None
        counts[r["id"]] = len(found["crossings"])
    if len(routes) < 2:
        return None
    fastest = routes[0]
    better = [{"id": r["id"], "crossings": counts[r["id"]], "duration_min": r["duration_min"],
               "distance_km": r["distance_km"]} for r in routes[1:] if counts[r["id"]] < counts[fastest["id"]]]
    return {"fastest": fastest["id"], "fastest_crossings": counts[fastest["id"]], "routes": better} if better else None


def _route_option(better: dict[str, Any]) -> dict[str, Any]:
    best = min(better["routes"], key=lambda r: r["crossings"])
    option = _option("change_route", ("اختيار طريق بديل", "Choose another route"),
                     (f"الطريق {best['id']} يقطع {best['crossings']} من الأودية بدل {better['fastest_crossings']} على الطريق "
                      f"الأسرع. هذا يقلل خطر الطريق فقط، لا خطر الوجهة نفسها.",
                      f"Road {best['id']} crosses {best['crossings']} wadi(s) instead of {better['fastest_crossings']} on the "
                      f"fastest road. This lowers the road's risk only, not the risk at the destination itself."), None)
    return option | {"routes": better["routes"]}


REQUIRED_TRIP_FIELDS = ("goal", "departure", "leader_email")    # start_point is optional
EMPTY = {"type": "FeatureCollection", "features": []}


def missing_fields(trip: dict[str, Any]) -> list[str]:
    return [f for f in REQUIRED_TRIP_FIELDS if not trip.get(f)]


def _data(tool_results: dict[str, Any], name: str) -> dict[str, Any]:
    r = tool_results.get(name)
    return r["data"] if isinstance(r, dict) and r.get("ok") is True and isinstance(r.get("data"), dict) else {}


def _feature(geometry, **properties) -> dict[str, Any]:
    return {"type": "Feature", "geometry": geometry, "properties": properties}


def _point(lat, lon, **properties) -> dict[str, Any]:
    return _feature({"type": "Point", "coordinates": [lon, lat]}, **properties)


def _collection(features) -> dict[str, Any]:
    return {"type": "FeatureCollection", "features": list(features)}


def build_map(tool_results: dict[str, Any], places: dict[str, Any] | None = None) -> dict[str, Any]:
    """Everything for the web page's map, all GeoJSON. Missing parts are empty collections."""
    routes = _data(tool_results, "road_routes").get("routes", [])
    crossings = []
    for r in routes:
        for c in _data(tool_results, f"road_crossings:{r['id']}").get("crossings", []):
            crossings.append(_point(c["lat"], c["lon"], route=r["id"], kind=c.get("kind"),
                                    name=c.get("waterway_name"), km_from_start=c.get("km_from_start")))
    as_feature = lambda r: _feature(r["line"], id=r["id"], duration_min=r["duration_min"], distance_km=r["distance_km"])

    basin = _data(tool_results, "upstream_basin")
    exit_ = _data(tool_results, "find_exit")
    exits = []
    if exit_.get("found"):
        exits = [_point(exit_["exit_lat"], exit_["exit_lon"], climb_m=exit_["climb_m"], walk_min=exit_["walk_min"],
                        steep=exit_.get("steep"), maps_link=exit_.get("maps_link")),
                 _feature(exit_["route"], kind="walk", route_source=exit_.get("route_source"))]
    return {
        "route": as_feature(routes[0]) if routes else EMPTY,
        "alt_routes": _collection(as_feature(r) for r in routes[1:]),
        "wadi_segments": _collection(crossings),
        "basins": _feature(basin["outline"], area_km2=basin.get("area_km2")) if basin.get("outline") else EMPTY,
        "exits": _collection(exits),
        "places": _collection(_point(lat, lon, role=role, name=name) for role, (lat, lon, name) in (places or {}).items()),
    }


def proposal_for(trip: dict[str, Any], risk: dict[str, Any], tool_results: dict[str, Any] | None = None) -> dict[str, Any]:
    if risk["level"] == 0:
        message, message_en = LEVEL_ZERO_MESSAGES.get(risk.get("cause"), LEVEL_ZERO_MESSAGES["ai_failed"])
    else:
        message = "راجع تقييم الخطر واختر كيف تريد المتابعة."
        message_en = "Review the risk assessment and choose how you want to continue."
    options = _make_options(risk["level"], risk.get("cause"), better_routes(tool_results or {}))
    return {"options": options, "message": message, "message_en": message_en,
            "recipients": [e for e in (trip.get("leader_email"), trip.get("backup_email")) if e]}


def build_run(trip: dict[str, Any], tool_results: dict[str, Any], run_id: str | None = None,
              plan: list | None = None, places: dict | None = None) -> dict[str, Any]:
    """The run object for GET /api/runs/{id} (its events are kept in the database, not here)."""
    missing = missing_fields(trip)
    if missing:
        risk = {"level": 0, "reasons": ["معلومات الرحلة ناقصة: " + "، ".join(missing)],
                "reasons_en": ["Trip details are missing: " + ", ".join(missing)], "numbers": {}, "cause": "missing_details"}
    else:
        risk = decide_risk(trip, tool_results)
    return {
        "run_id": run_id or f"r_{uuid4().hex[:10]}",
        "status": "awaiting_approval",
        "trip": trip,
        "plan": plan or [],
        "risk": risk,
        "proposal": proposal_for(trip, risk, tool_results),
        "map": build_map(tool_results, places),
    }
