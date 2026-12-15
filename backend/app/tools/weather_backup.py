"""Backup weather sources, used only when Open-Meteo refuses or fails.

Why: Open-Meteo's free service limits each internet address (about 10,000 calls a day). Hosting
services like Render share one address between many apps, so online the limit is often used up by
others and Open-Meteo answers "HTTP 429: too many requests". These backups have their own limits:

- Rain and the weather page: MET Norway (api.met.no, Norwegian Meteorological Institute), free, no key,
  asks every app to name itself in the User-Agent. Hourly rain for about the next 60 hours, then
  6-hour totals, up to 9 days ahead. https://api.met.no/doc/ForecastJSON
- Heights (for high ground): OpenTopoData (api.opentopodata.org), SRTM 90 m, free, no key.

There is no backup for past days (rain_history) or for the ensemble: those answer "failed", and the
agent says what it could not check. These functions raise ToolError on any problem; weather.py turns
that into the tool's answer.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from app import config
from app.tools.common import AMMAN, ToolError, http_json

MET_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
TOPO_URL = "https://api.opentopodata.org/v1/srtm90m"
MET_SOURCE = "met.no locationforecast (backup)"
TOPO_SOURCE = "opentopodata srtm90m (backup)"


def _agent() -> dict:
    """MET Norway refuses requests that don't say who is asking (403)."""
    return {"User-Agent": config.get("NOMINATIM_USER_AGENT") or "flood-guardian/0.1 (team visionZ)"}


def _local(text: str) -> datetime:
    """MET's UTC time ('2026-12-15T10:00:00Z') → Amman time without a zone (like Open-Meteo's)."""
    t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return t.astimezone(AMMAN).replace(tzinfo=None)


def _met(lat: float, lon: float) -> list[dict]:
    payload = http_json("GET", MET_URL, params={"lat": round(lat, 4), "lon": round(lon, 4)},
                        headers=_agent(), retries=1)
    series = (payload.get("properties") or {}).get("timeseries")
    if not series:
        raise ToolError("met.no answered without a forecast")
    return series


def _hourly_rain(series: list[dict]) -> tuple[dict[datetime, float], set[datetime]]:
    """Rain per hour (Amman time). Hourly where MET gives hours; a 6-hour total is spread evenly over
    its 6 hours (marked in the second result, so the answer can say it is less precise there)."""
    rain: dict[datetime, float] = {}
    spread: set[datetime] = set()
    for item in series:
        t, data = _local(item["time"]), item.get("data") or {}
        one, six = data.get("next_1_hours"), data.get("next_6_hours")
        if one and "precipitation_amount" in (one.get("details") or {}):
            rain[t] = float(one["details"]["precipitation_amount"])
            spread.discard(t)
        elif six and "precipitation_amount" in (six.get("details") or {}):
            for h in range(6):
                hour = t + timedelta(hours=h)
                if hour not in rain:
                    rain[hour] = float(six["details"]["precipitation_amount"]) / 6
                    spread.add(hour)
    return rain, spread


def _max_window(values: list[float], n: int) -> float:
    if len(values) <= n:
        return round(sum(values), 2)
    return round(max(sum(values[i:i + n]) for i in range(len(values) - n + 1)), 2)


def met_rain(points, start: datetime, end: datetime) -> dict:
    """The same answer as rain_forecast (Amman times without a zone), from MET Norway."""
    per_point, any_spread = [], set()
    for lat, lon in points:
        rain, spread = _hourly_rain(_met(lat, lon))
        per_point.append(rain)
        any_spread |= spread
    hours, hour = [], start.replace(minute=0, second=0, microsecond=0)
    while hour < end:
        values = [p[hour] for p in per_point if hour in p]
        if values:
            hours.append((hour, sum(values) / len(values)))
        hour += timedelta(hours=1)
    if not hours:
        raise ToolError("met.no has no hours for this time window (it forecasts about 9 days ahead)")
    mm = [round(v, 2) for _, v in hours]
    coarse = any(h in any_spread for h, _ in hours)
    return {
        "hourly": [{"time": h.isoformat(timespec="minutes"), "mm": v} for (h, _), v in zip(hours, mm)],
        "max_3h_mm": _max_window(mm, 3),
        "max_6h_mm": _max_window(mm, 6),
        "total_mm": round(sum(mm), 2),
        "points": len(points),
        "answered_by": "met.no (backup)",
        "note": ("Open-Meteo refused (limit for this address); MET Norway answered. "
                 + ("Part of the window comes from 6-hour totals spread evenly, so the 3-hour peak is less precise."
                    if coarse else "")).strip(),
        "_source": MET_SOURCE,
    }


def _wmo(symbol: str | None) -> int | None:
    """MET's picture name ('lightrain_showers_day') → the WMO-like code the pages already understand."""
    if not symbol:
        return None
    s = symbol.split("_")[0]
    if "thunder" in s:
        return 95
    if s.startswith("heavy") and any(w in s for w in ("rain", "sleet", "snow")):
        return 65
    if any(w in s for w in ("rain", "sleet", "snow", "showers")):
        return 61
    return {"fog": 45, "cloudy": 3, "partlycloudy": 2, "fair": 1, "clearsky": 0}.get(s, 3)


def met_now(lat: float, lon: float, days: int) -> dict:
    """The same answer as weather_now, from MET Norway (it has no 'feels like': that stays empty)."""
    series = _met(lat, lon)
    first = series[0].get("data") or {}
    details = (first.get("instant") or {}).get("details") or {}
    if "air_temperature" not in details:
        raise ToolError("met.no answered without current conditions")
    next_hour = first.get("next_1_hours") or first.get("next_6_hours") or {}
    rain, _ = _hourly_rain(series)

    by_day: dict[str, dict] = {}
    for item in series:
        t = _local(item["time"])
        temp = (((item.get("data") or {}).get("instant") or {}).get("details") or {}).get("air_temperature")
        day = by_day.setdefault(t.date().isoformat(), {"temps": [], "symbol": None, "gap": 99})
        if temp is not None:
            day["temps"].append(temp)
        period = (item.get("data") or {}).get("next_1_hours") or (item.get("data") or {}).get("next_6_hours")
        if period and abs(t.hour - 12) < day["gap"]:                    # the picture nearest midday
            day["symbol"], day["gap"] = (period.get("summary") or {}).get("symbol_code"), abs(t.hour - 12)
    daily = []
    for date_text, day in sorted(by_day.items())[:days]:
        if not day["temps"]:
            continue
        mm = round(sum(v for h, v in rain.items() if h.date().isoformat() == date_text), 1)
        code = _wmo(day["symbol"])
        if mm >= 1 and (code is None or code < 61):                     # a dry midday picture on a rainy day
            code = 61
        daily.append({"date": date_text, "weather_code": code, "max_c": max(day["temps"]),
                      "min_c": min(day["temps"]), "rain_mm": mm})
    return {
        "current": {
            "time": _local(series[0]["time"]).isoformat(timespec="minutes"),
            "temperature_c": details.get("air_temperature"),
            "feels_like_c": details.get("apparent_air_temperature"),
            "humidity_percent": details.get("relative_humidity"),
            "wind_kmh": round(details["wind_speed"] * 3.6, 1) if details.get("wind_speed") is not None else None,
            "rain_mm": (next_hour.get("details") or {}).get("precipitation_amount"),
            "weather_code": _wmo((next_hour.get("summary") or {}).get("symbol_code")),
        },
        "daily": daily,
        "answered_by": "met.no (backup)",
        "_source": MET_SOURCE,
    }


def topo_heights(points) -> dict:
    """The same answer as elevation, from OpenTopoData (one request, all points)."""
    payload = http_json("GET", TOPO_URL, params={"locations": "|".join(f"{lat},{lon}" for lat, lon in points)},
                        retries=1)
    if payload.get("status") != "OK":
        raise ToolError(f"opentopodata: {payload.get('error') or payload.get('status')}")
    heights = [r.get("elevation") for r in payload.get("results") or []]
    if len(heights) != len(points) or any(h is None for h in heights):
        raise ToolError("opentopodata returned missing heights")
    return {"elevations_m": [round(float(h), 1) for h in heights], "answered_by": "opentopodata (backup)",
            "_source": TOPO_SOURCE}

