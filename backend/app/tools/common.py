"""Shared helpers for every tool.

Two jobs:
1. One safe way to call an outside web service (timeout + retries + clear errors).
2. One shape for every tool result.

How a tool uses this:

    @tool("open-meteo forecast")
    def rain_forecast(points, start, end):
        payload = http_json("GET", URL, params={...})
        return {"max_3h_mm": ...}          # just the data

The @tool decorator wraps whatever the function returns as
{"ok": True, "source": ..., "fetched_at": ..., "data": ...}
and turns any error into {"ok": False, ..., "error": "..."} instead of crashing.
"""
from __future__ import annotations

import functools
import time
from datetime import datetime
from typing import Any, Callable
from zoneinfo import ZoneInfo

import requests

AMMAN = ZoneInfo("Asia/Amman")
TIMEOUT_S = 10      # give up on one attempt after this many seconds
RETRIES = 2         # extra attempts after the first one


class ToolError(Exception):
    """A problem we expect and can explain in one line (bad input, service down, not found)."""


def now_iso() -> str:
    """Current Amman time, e.g. '2026-12-10T21:28:01+03:00'."""
    return datetime.now(AMMAN).isoformat(timespec="seconds")


def ok(source: str, data: dict) -> dict:
    return {"ok": True, "source": source, "fetched_at": now_iso(), "data": data}


def fail(source: str, error: str) -> dict:
    return {"ok": False, "source": source, "fetched_at": now_iso(), "error": error}


def tool(source: str) -> Callable:
    """Decorator: turns a function that returns plain data into a tool that returns the envelope."""
    def wrap(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def inner(*args, **kwargs) -> dict:
            try:
                data = fn(*args, **kwargs)
                # A tool that answered from a backup says so in "_source" (e.g. weather_backup.py).
                used = data.pop("_source", source) if isinstance(data, dict) else source
                return ok(used, data)
            except ToolError as e:
                return fail(source, str(e))
            except Exception as e:                      # never let a tool crash the agent
                return fail(source, f"unexpected {type(e).__name__}: {e}")
        return inner
    return wrap


def _request(method: str, url: str, timeout: float, retries: int, **kwargs) -> requests.Response:
    """Send a request, retrying on timeouts, lost connections, 'too many requests' (429) and server errors (5xx)."""
    last_problem = ""
    for attempt in range(retries + 1):
        try:
            r = requests.request(method, url, timeout=timeout, **kwargs)
        except requests.Timeout:
            last_problem = f"timeout after {timeout} s"
        except requests.ConnectionError:
            last_problem = "could not connect"
        else:
            if r.status_code == 429 or r.status_code >= 500:
                last_problem = f"HTTP {r.status_code}"
            elif r.status_code >= 400:                  # our request was wrong: retrying won't help
                raise ToolError(f"HTTP {r.status_code}: {r.text[:200]}")
            else:
                return r
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))             # wait 1.5 s, then 3 s
    raise ToolError(last_problem)


def http_json(method: str, url: str, *, timeout: float = TIMEOUT_S, retries: int = RETRIES, **kwargs) -> Any:
    """Call a web API and return its JSON (as Python dicts/lists)."""
    r = _request(method, url, timeout, retries, **kwargs)
    try:
        return r.json()
    except ValueError:
        raise ToolError("the service did not answer with JSON")


def http_text(method: str, url: str, *, timeout: float = TIMEOUT_S, retries: int = RETRIES, **kwargs) -> str:
    """Call a web page and return its text (for HTML pages like the warnings site)."""
    return _request(method, url, timeout, retries, **kwargs).text
