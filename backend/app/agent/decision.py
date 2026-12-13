"""Ask the AI to assess trip risk using real tool results."""

import json
import re
from typing import Any

from app.config import get
from app.risk.metrics import summarize_risk_numbers
from app.tools.common import ToolError, http_json


ANTHROPIC_MESSAGES_URL = "https://api.anthropic.com/v1/messages"

REQUIRED_TOOLS = (
    "road_routes",
    "waterways_near",
    "road_crossings",
    "upstream_basin",
    "rain_forecast",
    "official_warnings",
    "elevation",
)


class RiskDecisionError(Exception):
    """Raised when the AI cannot make a valid decision from the available data."""


SYSTEM_PROMPT = """
You are the flood-risk decision component for a trip-planning system.

The tools provide evidence. You must choose the trip's risk level:
1 = low, 2 = medium, 3 = high.

Assess the route, not rainfall alone. Consider:
- rainfall over the upstream basin and its forecast timing;
- ensemble share and rainfall totals, if supplied;
- whether the route crosses or approaches a wadi;
- bridge, ford, or other road crossings;
- terrain and elevation evidence;
- official warnings and whether their affected area matches the route;
- group type and group size, if supplied.

Do not invent measurements, warnings, road conditions, or rainfall thresholds.
Use only the supplied evidence. If a warning's area cannot be matched to the
route, say that in the reasons. If critical tool data is missing, do not claim
the route is low risk.

Return only one JSON object with exactly these keys:
{
  "level": 1,
  "reasons": ["Arabic reason"],
  "numbers": {}
}

The level must be an integer from 1 to 3. Write user-facing reasons in Arabic.
The application will replace "numbers" with the measured values from the tools.
"""


def _check_required_tools(
    tool_results: dict[str, Any],
) -> None:
    failed = []

    for name in REQUIRED_TOOLS:
        result = tool_results.get(name)

        if not isinstance(result, dict) or result.get("ok") is not True:
            error = (
                result.get("error", "missing tool result")
                if isinstance(result, dict)
                else "missing tool result"
            )
            failed.append(f"{name}: {error}")

    if failed:
        raise RiskDecisionError(
            "Risk assessment cannot run because required tools failed: "
            + "; ".join(failed)
        )


def _compact(value: Any) -> Any:
    """Keep evidence useful to the model while dropping bulky map geometry."""
    if isinstance(value, dict):
        result = {}

        for key, item in value.items():
            if key in {"line", "polygon", "geometry", "route"}:
                continue
            result[key] = _compact(item)

        return result

    if isinstance(value, list):
        # Avoid sending very large coordinate/sample arrays to the model.
        return [_compact(item) for item in value[:100]]

    return value


def _parse_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()

    # Allow a model response wrapped in a JSON code fence.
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
            raise RiskDecisionError(
                "AI returned invalid JSON"
            ) from exc

    if not isinstance(value, dict):
        raise RiskDecisionError("AI response must be a JSON object")

    return value


def decide_risk(
    trip: dict[str, Any],
    tool_results: dict[str, Any],
) -> dict[str, Any]:
    """Return the AI-selected level and tool-calculated numbers."""

    api_key = get("ANTHROPIC_API_KEY").strip()
    model = get("ANTHROPIC_MODEL").strip()

    if not api_key:
        raise RiskDecisionError("ANTHROPIC_API_KEY is missing from .env")

    if not model:
        raise RiskDecisionError("ANTHROPIC_MODEL is missing from .env")

    _check_required_tools(tool_results)
    numbers = summarize_risk_numbers(tool_results)

    evidence = {
        "trip": trip,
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

    if type(level) is not int or level not in (1, 2, 3):
        raise RiskDecisionError(
            "AI risk level must be the integer 1, 2, or 3"
        )

    if (
        not isinstance(reasons, list)
        or not reasons
        or not all(isinstance(reason, str) for reason in reasons)
    ):
        raise RiskDecisionError(
            "AI must return a non-empty list of reasons"
        )

    # Keep the numeric evidence from the tools; don't let the model alter it.
    return {
        "level": level,
        "reasons": reasons,
        "numbers": numbers,
    }