"""Talking to Google Gemini (the AI the agent uses). One job: send a question, get JSON back.

Free tier rules we follow: Google may read what we send, so callers send only trip facts
(places, times, group size, weather and wadi data) - never names or email addresses.
"""
from __future__ import annotations

import json
import re
from app import config
from app.tools.common import ToolError, http_json

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
TIMEOUT_S = 60      # the AI can take a while to think; our default 10 s is too short
RETRIES = 1


class AIError(Exception):
    """The AI could not give a usable answer (no key, service down, blocked, or broken JSON)."""


def _read_json(text: str) -> dict:
    """The answer should be pure JSON; also accept it wrapped in ```json fences or extra words."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    for candidate in (cleaned, cleaned[cleaned.find("{"):cleaned.rfind("}") + 1]):
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    raise AIError("the AI did not answer with a JSON object")


def ask_json(system: str, user: str, schema: dict, max_tokens: int = 4096) -> dict:
    """Ask Gemini and return its answer as a dict shaped like `schema`."""
    key, model = config.get("GEMINI_API_KEY").strip(), config.get("GEMINI_MODEL").strip()
    if not key or not model:
        raise AIError("GEMINI_API_KEY or GEMINI_MODEL is empty in .env")
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {
            "temperature": 0.2,                       # low: we want steady, careful answers
            "maxOutputTokens": max_tokens,            # leaves room for the model's own thinking
            "responseMimeType": "application/json",   # answer in JSON ...
            "responseSchema": schema,                 # ... with exactly these fields
        },
    }
    try:
        answer = http_json("POST", URL.format(model=model), json=body, timeout=TIMEOUT_S, retries=RETRIES,
                           headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    except ToolError as e:
        raise AIError(f"Gemini request failed: {e}")

    blocked = (answer.get("promptFeedback") or {}).get("blockReason")
    if blocked:
        raise AIError(f"Gemini refused the request ({blocked})")
    candidates = answer.get("candidates") or []
    if not candidates:
        raise AIError("Gemini gave no answer")
    first = candidates[0]
    if first.get("finishReason") == "MAX_TOKENS":
        raise AIError("Gemini's answer was cut off (too long)")
    text = "".join(p.get("text", "") for p in (first.get("content") or {}).get("parts", []) if not p.get("thought"))
    return _read_json(text)

