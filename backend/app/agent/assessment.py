"""Build a trip run from trip details and tool results  """

from typing import Any
from uuid import uuid4

from app.agent.decision import decide_risk
from app.tools.common import now_iso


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


def build_run(
    trip: dict[str, Any],
    tool_results: dict[str, Any],
) -> dict[str, Any]:
    """Create the run object returned by GET /api/runs/{id}."""

    # As in the contract: start_point is optional (a trip can be "just go to this wadi").
    required_trip_fields = (
        "goal",
        "departure",
        "leader_email",
    )

    missing_trip_fields = [
        field for field in required_trip_fields
        if not trip.get(field)
    ]

    if missing_trip_fields:
        risk = {
            "level": 0,
            "reasons": [
                "معلومات الرحلة ناقصة: "
                + "، ".join(missing_trip_fields)
            ],
            "numbers": {},
        }
    else:
        risk = decide_risk(trip, tool_results)

    run_id = f"r_{uuid4().hex[:8]}"

    events = []
    sequence = 1

    for tool_name, result in tool_results.items():
        if not isinstance(result, dict):
            continue

        events.append({
            "seq": sequence,
            "at": result.get("fetched_at", now_iso()),
            "kind": "tool_result",
            "title": tool_name,
            "detail": (
                "Tool succeeded"
                if result.get("ok") is True
                else result.get("error", "Tool failed")
            ),
            "tool": tool_name,
            "source": result.get("source"),
        })
        sequence += 1

    events.append({
        "seq": sequence,
        "at": now_iso(),
        "kind": "risk",
        "title": "Trip risk assessment",
        "detail": f"Risk level: {risk['level']}",
    })

    if risk["level"] == 0:
        proposal_message = "لا تتوفر معلومات كافية لتقييم هذه الرحلة. أكمل المعلومات الناقصة قبل اتخاذ القرار."
    else:
        proposal_message = "راجع تقييم الخطر واختر كيف تريد المتابعة."

    routes_data = (
        tool_results.get("road_routes", {})
        .get("data", {})
        .get("routes", [])
    )

    return {
        "run_id": run_id,
        "status": "awaiting_approval",
        "trip": trip,
        "plan": [
            {
                "step": 1,
                "tool": "road_routes",
                "why": "Find routes between the start point and destination",
            },
            {
                "step": 2,
                "tool": "rain_forecast",
                "why": "Check rainfall during the trip time window",
            },
            {
                "step": 3,
                "tool": "official_warnings",
                "why": "Check official warnings that may affect the route",
            },
            {
                "step": 4,
                "tool": "AI risk assessment",
                "why": "Choose a risk level from the tool evidence",
            },
        ],
        "events": events,
        "risk": risk,
        "proposal": {
            "options": _make_options(risk["level"]),
            "message": proposal_message,
            "recipients": [
                email
                for email in (
                    trip.get("leader_email"),
                    trip.get("backup_email"),
                )
                if email
            ],
        },
        "map": {
            "route": routes_data[:1],
            "wadi_segments": (
                tool_results.get("road_crossings", {})
                .get("data", {})
                .get("crossings", [])
            ),
            "basins": tool_results.get("upstream_basin", {}),
            "exits": tool_results.get("find_exit", {}),
            "alt_routes": routes_data[1:],
        },
    }