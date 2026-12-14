"""Which Gemini models answer from OUR key right now, and how fast? (A check you run by hand.)

Run from the backend folder:
    python scripts/try_gemini.py                 # the Flash models your key can use
    python scripts/try_gemini.py gemini-3.6-flash gemini-3.5-flash-lite    # only these

For each model it sends one tiny question shaped like the agent's (JSON answer, short thinking) and
prints: answered or not, the error, and the seconds it took. It never prints the key.
Use the result to fill GEMINI_FALLBACK_MODELS in .env (models that answered, fastest first).
Google's busy periods come and go, so a model that fails now may answer later: run it twice.
"""
import sys
import time
from pathlib import Path

import requests

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from app import config  # noqa: E402

API = "https://generativelanguage.googleapis.com/v1beta"
TIMEOUT_S = 20
QUESTION = {
    "contents": [{"role": "user", "parts": [{"text": "Rain 2 mm in 3 hours, no warnings. Answer level 1."}]}],
    "generationConfig": {"temperature": 0.2, "maxOutputTokens": 256, "responseMimeType": "application/json",
                         "responseSchema": {"type": "OBJECT", "properties": {"level": {"type": "INTEGER"}},
                                            "required": ["level"]},
                         "thinkingConfig": {"thinkingLevel": "low"}},
}


def flash_models(key: str) -> list[str]:
    """The Flash models this key can call with generateContent (Google's own list)."""
    names, page = [], None
    while True:
        r = requests.get(f"{API}/models", headers={"x-goog-api-key": key}, timeout=TIMEOUT_S,
                         params={"pageSize": 100, **({"pageToken": page} if page else {})})
        r.raise_for_status()
        body = r.json()
        for m in body.get("models", []):
            name = m["name"].removeprefix("models/")
            if "generateContent" in m.get("supportedGenerationMethods", []) and "flash" in name \
                    and not any(w in name for w in ("image", "tts", "audio", "live", "embedding")):
                names.append(name)
        page = body.get("nextPageToken")
        if not page:
            return names


def try_model(key: str, name: str) -> tuple[str, float]:
    started = time.monotonic()
    body = QUESTION
    for attempt in range(2):
        try:
            r = requests.post(f"{API}/models/{name}:generateContent", json=body, timeout=TIMEOUT_S,
                              headers={"x-goog-api-key": key, "Content-Type": "application/json"})
        except requests.Timeout:
            return f"no answer within {TIMEOUT_S} s", time.monotonic() - started
        except requests.ConnectionError:
            return "could not connect", time.monotonic() - started
        if r.status_code == 400 and "thinking" in r.text.lower() and attempt == 0:   # no thinking levels here
            body = QUESTION | {"generationConfig": {k: v for k, v in QUESTION["generationConfig"].items()
                                                    if k != "thinkingConfig"}}
            continue
        if r.ok:
            return "ANSWERED", time.monotonic() - started
        return f"HTTP {r.status_code} {r.text[:90]!r}", time.monotonic() - started
    return "failed", time.monotonic() - started


def main() -> None:
    key = config.get("GEMINI_API_KEY").strip()
    if not key:
        sys.exit("GEMINI_API_KEY is empty in .env")
    names = sys.argv[1:] or flash_models(key)
    print(f"Trying {len(names)} model(s), at most {TIMEOUT_S} s each. Now in .env: GEMINI_MODEL="
          f"{config.get('GEMINI_MODEL')}  GEMINI_FALLBACK_MODELS={config.get('GEMINI_FALLBACK_MODELS')}\n")
    answered = []
    for name in names:
        result, seconds = try_model(key, name)
        print(f"  {name:<40} {seconds:5.1f} s   {result}")
        if result == "ANSWERED":
            answered.append((seconds, name))
    print()
    if answered:
        print("Answered, fastest first:", ", ".join(n for _, n in sorted(answered)))
    else:
        print("No model answered right now. Google is busy: try again in a few minutes.")


if __name__ == "__main__":
    main()
