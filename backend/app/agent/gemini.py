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
# Google's free tier often turns requests away when its servers are busy (HTTP 503, sometimes 429).
# Waiting a long time does not help much, but another model often has room. So: each try waits at most
# TRY_TIMEOUT_S, the next try goes to the next model in GEMINI_MODEL + GEMINI_FALLBACK_MODELS, and we
# give up after about TOTAL_BUDGET_S. The run then says "busy", and the agent tries again by itself later.
TRY_TIMEOUT_S = 20
TOTAL_BUDGET_S = 45
SAME_MODEL_PAUSE_S = 4          # with only one model, a short pause before trying it again
THINKING_LEVEL = "low"          # less "thinking" = a much faster answer; enough for this one decision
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


def models_to_try() -> list[str]:
    """GEMINI_MODEL, then the models in GEMINI_FALLBACK_MODELS (comma-separated, optional)."""
    first = config.get("GEMINI_MODEL").strip()
    extra = config.get("GEMINI_FALLBACK_MODELS") or config.get("GEMINI_FALLBACK_MODEL")
    names = [first] + [m.strip() for m in extra.split(",") if m.strip()]
    unique = list(dict.fromkeys(n for n in names if n))
    return unique if len(unique) > 1 else unique * 2      # one model: try it twice


def _send(name: str, key: str, body: dict, timeout: float) -> dict:
    url = URL.format(model=name)
    headers = {"x-goog-api-key": key, "Content-Type": "application/json"}
    try:
        return http_json("POST", url, json=body, timeout=timeout, retries=0, headers=headers)
    except ToolError as e:
        if "HTTP 400" in str(e) and "thinking" in str(e).lower():          # a model without thinking levels
            plain = body | {"generationConfig": {k: v for k, v in body["generationConfig"].items() if k != "thinkingConfig"}}
            return http_json("POST", url, json=plain, timeout=timeout, retries=0, headers=headers)
        raise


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
            "thinkingConfig": {"thinkingLevel": THINKING_LEVEL},
        },
    }
    started, problems, answer = time.monotonic(), [], None
    plan = models_to_try()
    for i, name in enumerate(plan):
        left = TOTAL_BUDGET_S - (time.monotonic() - started)
        if i > 0 and left < 8:                                 # not enough time left for a real try
            break
        if i > 0 and name == plan[i - 1]:
            time.sleep(SAME_MODEL_PAUSE_S)
        try:
            answer = _send(name, key, body, timeout=min(TRY_TIMEOUT_S, max(8.0, left)))
            break
        except ToolError as e:
            busy = any(sign in str(e) for sign in BUSY_SIGNS)
            if not busy and i == 0:                             # our request or key is wrong: no point going on
                raise AIError(f"Gemini request failed: {e}")
            problems.append(f"{name}: {str(e)[:80]}")          # a busy model, or a fallback name that is wrong
    if answer is None:
        raise AIError("Gemini busy: " + "; ".join(problems), busy=True)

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

