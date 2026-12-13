"""Ask the AI to assess trip risk using the tools real results."""

import json
import re
from typing import Any

from app.config import get
from app.risk.metrics import summarize_risk_numbers
from app.tools.common import ToolError, http_json


ANTHROPIC_MESSAGES_URL = "https://api.anthropic.com/v1/messages"

REQUIRED_TOOLS = (
    "geocode",
    "road_routes",
    "waterways_near",
    "road_crossings",
    "upstream_basin",
    "rain_forecast",
    "rain_ensemble",
    "elevation",
    "official_warnings",
)


class RiskDecisionError(Exception):
    """Raised when a valid AI risk decision cannot be produced."""


SYSTEM_PROMPT = """
You are the AI risk assessor for a flash-flood trip planning system.

Choose one risk level:
0 = insufficient information to assess
1 = low
2 = medium
3 = high

Assess the route, not rainfall alone. Consider:
- rainfall over upstream basins and its forecast timing;
- ensemble share and rainfall totals;
- whether the route crosses or approaches a wadi;
- bridges, fords, and other road crossings;
- terrain and elevation evidence;
- official warnings and whether their affected area matches the route;
- group type and group size.

Do not invent measurements, warnings, road conditions, or thresholds.

Return level 0 if required information is missing, a required tool failed,
or the evidence is too incomplete or conflicting to assess responsibly.
For level 0, list the missing or conflicting information in the reasons.
Never describe level 0 as low risk or as permission to go.

Use:
- level 1 only when available evidence supports low risk;
- level 2 when evidence indicates a meaningful but not highest risk;
- level 3 when evidence indicates high risk, such as a relevant severe
  official warning, a road closure, or multiple serious flood signals.

Return only one JSON object with exactly these keys:
{
  "level": 0,
  "reasons": ["Arabic reason"],
  "numbers": {}
}

The level must be an integer from 0 to 3.
Write user-facing reasons in Arabic.
The application will replace "numbers" with values calculated from tool results.
"""


def _tool_gaps(
    tool_results: dict[str, Any],
) -> list[str]:
    """Return required tool names that failed or have no result."""
    gaps = []

    for name in REQUIRED_TOOLS:
        result = tool_results.get(name)

        if not isinstance(result, dict):
            gaps.append(f"{name}: missing result")
        elif result.get("ok") is not True:
            error = result.get("error", "tool failed")
            gaps.append(f"{name}: {error}")

    return gaps


def _compact(value: Any) -> Any:
    """Drop large map geometries before sending evidence to the AI."""
    if isinstance(value, dict):
        compacted = {}

        for key, item in value.items():
            if key in {"line", "polygon", "geometry", "route"}:
                continue
            compacted[key] = _compact(item)

        return compacted

    if isinstance(value, list):
        return [_compact(item) for item in value[:100]]

    return value


def _parse_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")

        if start < 0 or end <= start:
            raise RiskDecisionError("AI did not return a JSON decision")

        try:
            value = json.loads(cleaned[start:end + 1])
        except json.JSONDecodeError as exc:
            raise RiskDecisionError("AI returned invalid JSON") from exc

    if not isinstance(value, dict):
        raise RiskDecisionError("AI response must be a JSON object")

    return value


def decide_risk(
    trip: dict[str, Any],
    tool_results: dict[str, Any],
) -> dict[str, Any]:
    """Return the AI-selected risk level and tool-calculated numbers."""

    api_key = get("ANTHROPIC_API_KEY").strip()
    model = get("ANTHROPIC_MODEL").strip()

    if not api_key:
        raise RiskDecisionError("ANTHROPIC_API_KEY is missing from .env")

    if not model:
        raise RiskDecisionError("ANTHROPIC_MODEL is missing from .env")

    numbers = summarize_risk_numbers(tool_results)

    evidence = {
        "trip": trip,
        "tool_gaps": _tool_gaps(tool_results),
        "tool_results": _compact(tool_results),
        "measured_numbers": numbers,
    }

    try:
        response = http_json(
            "POST",
            ANTHROPIC_MESSAGES_URL,
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 700,
                "system": SYSTEM_PROMPT,
                "messages": [
                    {
                        "role": "user",
                        "content": json.dumps(
                            evidence,
                            ensure_ascii=False,
                        ),
                    }
                ],
            },
        )
    except ToolError as exc:
        raise RiskDecisionError(
            f"AI service request failed: {exc}"
        ) from exc

    text_blocks = [
        block.get("text", "")
        for block in response.get("content", [])
        if block.get("type") == "text"
    ]

    if not text_blocks:
        raise RiskDecisionError("AI returned no text decision")

    decision = _parse_json("\n".join(text_blocks))

    level = decision.get("level")
    reasons = decision.get("reasons")

    if type(level) is not int or level not in (0, 1, 2, 3):
        raise RiskDecisionError(
            "AI risk level must be the integer 0, 1, 2, or 3" 
        )

    if (
        not isinstance(reasons, list)
        or not reasons
        or not all(isinstance(reason, str) for reason in reasons)
    ):
        raise RiskDecisionError(
            "AI must return a non-empty list of reasons"
        )

    return {
        "level": level,
        "reasons": reasons,
        "numbers": numbers,
    }