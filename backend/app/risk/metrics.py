"""Collect numeric evidence from tool envelopes. Does not assign risk level."""

from typing import Any


def _tool_data(
    tool_results: dict[str, Any],
    tool_name: str,
) -> dict[str, Any]:
    result = tool_results.get(tool_name, {})

    if not isinstance(result, dict) or result.get("ok") is not True:
        return {}

    data = result.get("data", {})


def summarize_risk_numbers(
    tool_results: dict[str, Any],
) -> dict[str, Any]:
    rain = _tool_data(tool_results, "rain_forecast")
    ensemble = _tool_data(tool_results, "rain_ensemble")
    basin = _tool_data(tool_results, "upstream_basin")
    waterways = _tool_data(tool_results, "waterways_near")
    crossings = _tool_data(tool_results, "road_crossings")
    warnings = _tool_data(tool_results, "official_warnings")

    numbers = {}

    # These values come from tools. The AI decides what they mean for the trip.
    for key in ("max_3h_mm", "max_6h_mm", "total_mm"):
        value = rain.get(key)
        if isinstance(value, (int, float)):
            numbers[key] = value

    for key in ("share_above", "median_max_3h_mm"):
        value = ensemble.get(key)
        if isinstance(value, (int, float)):
            numbers[key] = value

    area = basin.get("area_km2")
    if isinstance(area, (int, float)):
        numbers["basin_area_km2"] = area

    points = waterways.get("points", [])
    if isinstance(points, list):
        numbers["wadi_points"] = sum(
            point.get("in_wadi") is True
            for point in points
            if isinstance(point, dict)
        )

    crossing_list = crossings.get("crossings", [])
    if isinstance(crossing_list, list):
        numbers["road_crossings"] = len(crossing_list)

    warning_list = warnings.get("warnings", [])
    if isinstance(warning_list, list):
        numbers["official_warnings"] = len(warning_list)

    return numbers

source ~/.venvs/flood/bin/activate