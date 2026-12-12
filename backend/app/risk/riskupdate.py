"""Route-based flood risk analysis.

This module analyzes data supplied by the route, weather, and map tools.
It does not fetch routes, weather, or terrain data by itself.
"""

from __future__ import annotations

from typing import Any


LEVEL_ORDER = {
    "low": 1,
    "medium": 2,
    "high": 3,
    "unknown": 0,
}


def analyze_segment(segment: dict[str, Any]) -> dict[str, Any]:
    """Assess one segment of a route.

    Required fields:
      id, name
      rain_level: low | medium | high | unknown
      official_warning: none | advisory | warning | None
      wadi_crossing, floodplain, low_lying, road_closed: bool | None
    """
    required_fields = [
        "id",
        "name",
        "rain_level",
        "official_warning",
        "wadi_crossing",
        "floodplain",
        "low_lying",
        "road_closed",
    ]

    missing = [
        field for field in required_fields
        if field not in segment or segment[field] is None
    ]

    reasons = []

    # These conditions are enough to flag high risk even if another field is missing.
    if segment.get("road_closed") is True:
        reasons.append("Road reported closed")

    if segment.get("official_warning") == "warning":
        reasons.append("Official warning is active")

    if segment.get("rain_level") == "high":
        reasons.append("High rainfall risk")

    if reasons:
        return {
            "segment_id": segment.get("id"),
            "segment_name": segment.get("name", "Unnamed segment"),
            "level": "high",
            "recommendation": "avoid_route",
            "reasons": reasons,
            "missing_data": missing,
        }

    if segment.get("official_warning") == "advisory":
        reasons.append("Official weather advisory")

    if segment.get("rain_level") == "medium":
        reasons.append("Medium rainfall risk")

    if segment.get("wadi_crossing") is True:
        reasons.append("Route crosses a wadi")

    if segment.get("floodplain") is True:
        reasons.append("Route crosses a flood-prone plain")

    if segment.get("low_lying") is True:
        reasons.append("Route includes low-lying ground")

    if missing:
        return {
            "segment_id": segment.get("id"),
            "segment_name": segment.get("name", "Unnamed segment"),
            "level": "unknown",
            "recommendation": "hold_for_data",
            "reasons": reasons,
            "missing_data": missing,
        }

    if reasons:
        return {
            "segment_id": segment["id"],
            "segment_name": segment["name"],
            "level": "medium",
            "recommendation": "consider_an_alternative",
            "reasons": reasons,
            "missing_data": [],
        }

    return {
        "segment_id": segment["id"],
        "segment_name": segment["name"],
        "level": "low",
        "recommendation": "continue_to_human_review",
        "reasons": ["No listed risk indicators were found"],
        "missing_data": [],
    }


def analyze_route(segments: list[dict[str, Any]]) -> dict[str, Any]:
    """Assess all route segments and return the overall route risk."""
    if not segments:
        return {
            "level": "unknown",
            "recommendation": "hold_for_data",
            "reasons": ["No route segments were provided"],
            "segments": [],
            "human_approval_required": True,
        }

    results = [analyze_segment(segment) for segment in segments]

    # Overall route risk is the highest known segment risk.
    known_results = [
        result for result in results
        if result["level"] != "unknown"
    ]

    if known_results:
        highest = max(
            known_results,
            key=lambda result: LEVEL_ORDER[result["level"]],
        )
    else:
        highest = None

    # A known high risk remains high even if another segment has missing data.
    if highest and highest["level"] == "high":
        overall_level = "high"
        recommendation = "avoid_route"
    # If there is missing route data, do not call the whole route low or medium.
    elif any(result["level"] == "unknown" for result in results):
        overall_level = "unknown"
        recommendation = "hold_for_data"
    elif highest and highest["level"] == "medium":
        overall_level = "medium"
        recommendation = "consider_an_alternative"
    else:
        overall_level = "low"
        recommendation = "continue_to_human_review"

    risky_segments = [
        {
            "id": result["segment_id"],
            "name": result["segment_name"],
            "level": result["level"],
            "reasons": result["reasons"],
        }
        for result in results
        if result["level"] in ("medium", "high", "unknown")
    ]

    return {
        "level": overall_level,
        "recommendation": recommendation,
        "risky_segments": risky_segments,
        "segments": results,
        "human_approval_required": True,
    }


from app.risk.engine import analyze_route

route_segments = [
    {
        "id": "segment-1",
        "name": "Road near the wadi",
        "rain_level": "medium",
        "official_warning": "none",
        "wadi_crossing": True,
        "floodplain": False,
        "low_lying": True,
        "road_closed": False,
    },
    {
        "id": "segment-2",
        "name": "Road through the plain",
        "rain_level": "low",
        "official_warning": "none",
        "wadi_crossing": False,
        "floodplain": True,
        "low_lying": False,
        "road_closed": False,
    },
]

result = analyze_route(route_segments)
print(result)