"""Build a trip run from trip details and tool results  """

from typing import Any
from uuid import uuid4

from app.agent.decision import decide_risk
from app.tools.common import now_iso


def _make_options(level: int) -> list[dict[str, Any]]:
    if level == 0:
        return [
            {
                "id": "complete_information",
                "label": "Complete missing information",
                "level": 0,
                "extra_min": 0,
            },
            {
                "id": "cancel",
                "label": "Cancel the trip",
                "level": 0,
                "extra_min": 0,
            },
        ]

    if level == 1:
        return [
            {
                "id": "go",
                "label": "Approve the plan",
                "level": 1,
                "extra_min": 0,
            },
            {
                "id": "cancel",
                "label": "Cancel the trip",
                "level": 1,
                "extra_min": 0,
            },
        ]

    if level == 2:
        return [
            {
                "id": "delay",
                "label": "Delay the trip",
                "level": 1,
                "extra_min": 0,
            },
            { 
                "id": "change_route",
                "label": "Choose an alternative route",
                "level": 1,
                "extra_min": 0,
            },
            {
                "id": "cancel",
                "label": "Cancel the trip",
                "level": 2,
                "extra_min": 0,
            },
        ]

    return [
        {
            "id": "cancel",
            "label": "Cancel the trip",
            "level": 1,
            "extra_min": 0,
        },
        {
            "id": "delay",
            "label": "Delay the trip",
            "level": 1,
            "extra_min": 0,
        },
    ]


def build_run(
    trip: dict[str, Any],
    tool_results: dict[str, Any],
) -> dict[str, Any]:
    """Create the run object returned by GET /api/runs/{id}."""

    required_trip_fields = (
        "goal",
        "start_point",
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
                "Missing trip information: "
                + ", ".join(missing_trip_fields)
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
        proposal_message = (
            "There is not enough information to assess this trip. "
            "Complete the missing information before treating the route as safe."
        )
    else:
        proposal_message = (
            "Review the risk assessment and choose how to proceed."
        )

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