"""Talking to Google Gemini (the AI the agent uses). One job: send a question, get JSON back.

Free tier rules we follow: Google may read what we send, so callers send only trip facts
(places, times, group size, weather and wadi data) - never names or email addresses.
"""
from __future__ import annotations

import json
import re
import time

from app import config
from app.tools.common import ToolError, http_json

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
TIMEOUT_S = 60
# Google's free tier is often busy for a few seconds (HTTP 503 or 429). Waiting usually fixes it,
# so a busy answer is tried again after these pauses (seconds): 3 tries in all, about 30 s at most.
BUSY_WAITS_S = (8, 20)
BUSY_SIGNS = ("HTTP 429", "HTTP 500", "HTTP 502", "HTTP 503", "HTTP 504", "timeout", "could not connect")


class AIError(Exception):
    """The AI could not give a usable answer (no key, service down, blocked, or broken JSON).
    `busy` is True when Google was only busy (worth trying again later), False for other problems."""

    def __init__(self, message: str, busy: bool = False):
        super().__init__(message)
        self.busy = busy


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
    # The last try may use a second model (GEMINI_FALLBACK_MODEL in .env, optional), in case only
    # the first one is overloaded.
    fallback = config.get("GEMINI_FALLBACK_MODEL").strip()
    models = [model] * len(BUSY_WAITS_S) + [fallback or model]
    for attempt, name in enumerate(models):
        try:
            answer = http_json("POST", URL.format(model=name), json=body, timeout=TIMEOUT_S, retries=0,
                               headers={"x-goog-api-key": key, "Content-Type": "application/json"})
            break
        except ToolError as e:
            busy = any(sign in str(e) for sign in BUSY_SIGNS)
            if not busy:
                raise AIError(f"Gemini request failed: {e}")
            if attempt == len(models) - 1:
                raise AIError(f"Gemini request failed: {e} (busy after {len(models)} tries)", busy=True)
            time.sleep(BUSY_WAITS_S[attempt])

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

