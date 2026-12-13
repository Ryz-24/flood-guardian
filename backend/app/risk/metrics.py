"""Collect the measured numbers from the tool results. Pure bookkeeping: no judging, no AI.

The AI decides what the numbers mean; these numbers are shown next to its decision exactly as
the tools measured them, so the AI can never change them.

Tool results are a dict {tool name: envelope}. Tools that run once per route use the name
plus the route id, e.g. "road_crossings:r1", "road_crossings:r2".
"""
from __future__ import annotations

from typing import Any


def _tool_data(tool_results: dict[str, Any], tool_name: str) -> dict[str, Any]:
    """The `data` of a tool that succeeded, or {} if it failed or never ran."""
    result = tool_results.get(tool_name, {})
    if not isinstance(result, dict) or result.get("ok") is not True:
        return {}
    data = result.get("data", {})
    return data if isinstance(data, dict) else {}


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def summarize_risk_numbers(tool_results: dict[str, Any]) -> dict[str, Any]:
    rain = _tool_data(tool_results, "rain_forecast")
    ensemble = _tool_data(tool_results, "rain_ensemble")
    basin = _tool_data(tool_results, "upstream_basin")
    waterways = _tool_data(tool_results, "waterways_near")
    warnings = _tool_data(tool_results, "official_warnings")

    numbers: dict[str, Any] = {}
    for key in ("max_3h_mm", "max_6h_mm", "total_mm"):
        if _number(rain.get(key)):
            numbers[key] = rain[key]
    for key in ("share_above", "median_max_3h_mm", "highest_max_3h_mm", "threshold_3h_mm"):
        if _number(ensemble.get(key)):
            numbers[f"ensemble_{key}"] = ensemble[key]
    if _number(basin.get("area_km2")):
        numbers["basin_area_km2"] = basin["area_km2"]

    points = waterways.get("points")
    if isinstance(points, list):
        numbers["points_in_wadi"] = sum(1 for p in points if isinstance(p, dict) and p.get("in_wadi") is True)

    crossings = {}
    for name in tool_results:
        if name == "road_crossings" or name.startswith("road_crossings:"):
            data = _tool_data(tool_results, name)
            if isinstance(data.get("crossings"), list):
                crossings[name.partition(":")[2] or "route"] = len(data["crossings"])
    if crossings:
        numbers["wadi_crossings_by_route"] = crossings

    found = warnings.get("warnings")
    if isinstance(found, list):
        found = [w for w in found if isinstance(w, dict)]
        numbers["official_warnings_in_window"] = len(found)
        numbers["official_warnings_covering_trip"] = sum(1 for w in found if w.get("covers_points") is True)
        numbers["official_warnings_about_rain_or_flood"] = sum(
            1 for w in found if w.get("mentions_rain") or w.get("mentions_flood"))
    return numbers
