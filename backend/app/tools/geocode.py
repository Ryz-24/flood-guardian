"""Place lookup: turns a place name (Arabic or English) into coordinates, using Nominatim (OpenStreetMap).

Nominatim's house rules, which we follow:
1. Every request says who we are (User-Agent from .env).
2. At most one request per second.
3. Don't ask for the same place twice: answers are remembered.
"""
from __future__ import annotations

import time

from app import config
from app.tools.common import ToolError, http_json, tool

SEARCH_URL = "https://nominatim.openstreetmap.org/search"
MIN_SECONDS_BETWEEN_CALLS = 1.0

_last_call = 0.0                 # when we last called Nominatim (rule 2)
_cache: dict[str, list] = {}     # place name → answer we already got (rule 3)


def _headers() -> dict:
    """Rule 1: tell Nominatim who we are."""
    agent = config.get("NOMINATIM_USER_AGENT") or "flood-guardian/0.1 (team visionZ)"
    return {"User-Agent": agent}


def _wait_your_turn() -> None:
    """Rule 2: if the last call was less than 1 second ago, wait for the rest of that second."""
    global _last_call
    wait = MIN_SECONDS_BETWEEN_CALLS - (time.monotonic() - _last_call)
    if wait > 0:
        time.sleep(wait)
    _last_call = time.monotonic()


def _search(place: str) -> list:
    """Ask Nominatim, unless we already asked about this place (rule 3)."""
    key = place.strip().lower()
    if key in _cache:
        return _cache[key]
    _wait_your_turn()
    results = http_json("GET", SEARCH_URL, headers=_headers(), params={
        "q": place,
        "format": "jsonv2",
        "countrycodes": "jo",          # Jordan only
        "accept-language": "ar,en",    # names in Arabic first
        "addressdetails": 1,
        "limit": 5,
    })
    _cache[key] = results
    return results


def _simplify(r: dict) -> dict:
    """Keep only what we need from one Nominatim result, as numbers, not text."""
    return {
        "lat": round(float(r["lat"]), 5),
        "lon": round(float(r["lon"]), 5),
        "name": r.get("name") or r["display_name"].split(",")[0],
        "full_name": r["display_name"],
        "kind": f'{r.get("category")}/{r.get("type")}',      # e.g. "place/city", "natural/valley"
        "country_code": r.get("address", {}).get("country_code", "jo"),
    }


@tool("nominatim (openstreetmap)")
def geocode(place: str) -> dict:
    """The best match for `place` in Jordan, plus up to 4 other candidates."""
    if not place or not place.strip():
        raise ToolError("no place name given")
    if len(place) > 200:
        raise ToolError("the place name is too long")

    results = _search(place)
    if not results:
        raise ToolError(f"no place called '{place}' was found in Jordan")

    best = _simplify(results[0])
    return {**best, "candidates": [_simplify(r) for r in results[1:]]}

