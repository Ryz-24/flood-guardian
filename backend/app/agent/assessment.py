"""Build a trip run from trip details and tool results  """

from typing import Any
from uuid import uuid4

from app.agent.decision import decide_risk


def _option(option_id: str, label: str, why: str, level) -> dict[str, Any]:
    # "level" is the risk AFTER this choice. It is only filled when the tools have checked it
    # (e.g. "go" keeps today's checked level); otherwise None until the agent re-checks it.
    return {"id": option_id, "label": label, "why": why, "level": level, "extra_min": 0}


def _make_options(level: int) -> list[dict[str, Any]]:
    cancel = _option("cancel", "إلغاء الرحلة", "لا يتعرض أحد لأي خطر من السيول.", None)
    if level == 0:
        return [
            _option("complete_information", "إكمال المعلومات الناقصة",
                    "لا يمكن تقييم الخطر قبل توفر المعلومات الناقصة.", None),
            cancel,
        ]
    if level == 1:
        return [
            _option("go", "اعتماد الخطة كما هي", "التقييم الحالي منخفض الخطر، مع متابعة الطقس حتى موعد الرحلة.", 1),
            cancel,
        ]
    if level == 2:
        return [
            _option("delay", "تأجيل الرحلة", "قد يقل الخطر في وقت لاحق؛ سيعاد الفحص للموعد الجديد.", None),
            _option("change_route", "اختيار طريق بديل", "طريق لا يقطع الأودية نفسها قد يقلل الخطر؛ سيُفحص قبل اعتماده.", None),
            cancel,
        ]
    return [
        cancel,
        _option("delay", "تأجيل الرحلة", "الخطر مرتفع في الموعد الحالي؛ سيعاد الفحص للموعد الجديد.", None),
    ]


REQUIRED_TRIP_FIELDS = ("goal", "departure", "leader_email")    # as in the contract; start_point is optional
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
    """Everything for Hadeel's map, all GeoJSON (contract section 5). Missing parts are empty collections."""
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


def proposal_for(trip: dict[str, Any], risk: dict[str, Any]) -> dict[str, Any]:
    if risk["level"] == 0:
        message = "لا تتوفر معلومات كافية لتقييم هذه الرحلة. أكمل المعلومات الناقصة قبل اتخاذ القرار."
    else:
        message = "راجع تقييم الخطر واختر كيف تريد المتابعة."
    return {"options": _make_options(risk["level"]), "message": message,
            "recipients": [e for e in (trip.get("leader_email"), trip.get("backup_email")) if e]}


def build_run(trip: dict[str, Any], tool_results: dict[str, Any], run_id: str | None = None,
              plan: list | None = None, places: dict | None = None) -> dict[str, Any]:
    """The run object for GET /api/runs/{id} (its events are kept in the database, not here)."""
    missing = missing_fields(trip)
    if missing:
        risk = {"level": 0, "reasons": ["معلومات الرحلة ناقصة: " + "، ".join(missing)], "numbers": {}}
    else:
        risk = decide_risk(trip, tool_results)
    return {
        "run_id": run_id or f"r_{uuid4().hex[:10]}",
        "status": "awaiting_approval",
        "trip": trip,
        "plan": plan or [],
        "risk": risk,
        "proposal": proposal_for(trip, risk),
        "map": build_map(tool_results, places),
    }
