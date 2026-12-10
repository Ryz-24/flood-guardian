"""Weather tools: how much rain falls on a set of points, from Open-Meteo (no key)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from app.tools.common import AMMAN, ToolError, http_json, tool

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
MAX_POINTS = 50
MAX_DAYS_AHEAD = 15      # Open-Meteo forecasts reach about 16 days

def _check_points(points: list[tuple[float, float]]) -> None:
    """Stop early with a clear message if the points make no sense."""
    if not points:
        raise ToolError("no points given")
    if len(points) > MAX_POINTS:
        raise ToolError(f"too many points ({len(points)}), the limit is {MAX_POINTS}")
    for lat, lon in points:
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ToolError(f"impossible coordinate ({lat}, {lon})")


def _to_local(t: str | datetime) -> datetime:
    """Accept '2026-12-12T09:00', '2026-12-12T09:00+03:00' or a datetime.
    Return it as Amman time with the zone removed, because Open-Meteo's times have no zone."""
    if isinstance(t, str):
        t = datetime.fromisoformat(t)
    if t.tzinfo is not None:
        t = t.astimezone(AMMAN).replace(tzinfo=None)
    return t

def _params(points, start_date: str, end_date: str) -> dict:
    """Build the part of the web address after the '?'."""
    return {
        "latitude": ",".join(str(lat) for lat, _ in points),
        "longitude": ",".join(str(lon) for _, lon in points),
        "hourly": "precipitation",
        "timezone": "Asia/Amman",
        "start_date": start_date,
        "end_date": end_date,
    }


def _max_window(values: list[float], n: int) -> float:
    """Largest sum of n hours in a row."""
    if len(values) <= n:
        return round(sum(values), 2)
    return round(max(sum(values[i:i + n]) for i in range(len(values) - n + 1)), 2)


def _summarise(payload, start: datetime, end: datetime) -> dict:
    """Turn Open-Meteo's answer into the data."""
    locations = payload if isinstance(payload, list) else [payload]
    times = locations[0]["hourly"]["time"]

    hourly = []
    for i, t in enumerate(times):
        when = datetime.fromisoformat(t)
        if start <= when < end:                      # keep only the hours of the trip
            values = [loc["hourly"]["precipitation"][i] for loc in locations]
            values = [v for v in values if v is not None]
            mm = sum(values) / len(values) if values else 0.0
            hourly.append({"time": t, "mm": round(mm, 2)})

    if not hourly:
        raise ToolError("no hours of data in the requested time window")

    mm = [h["mm"] for h in hourly]
    return {
        "hourly": hourly,
        "max_3h_mm": _max_window(mm, 3),
        "max_6h_mm": _max_window(mm, 6),
        "total_mm": round(sum(mm), 2),
        "points": len(locations),
    }

@tool("open-meteo forecast")
def rain_forecast(points, start, end) -> dict:
    """Rain expected over `points` between `start` and `end` (Amman time)."""
    _check_points(points)
    start, end = _to_local(start), _to_local(end)
    if end <= start:
        raise ToolError("the end time must be after the start time")
    if start.date() > date.today() + timedelta(days=MAX_DAYS_AHEAD):
        raise ToolError(f"too far ahead: forecasts only reach {MAX_DAYS_AHEAD} days")

    payload = http_json("GET", FORECAST_URL,
                        params=_params(points, start.date().isoformat(), end.date().isoformat()))
    return _summarise(payload, start, end)


@tool("open-meteo archive")
def rain_history(points, day) -> dict:
    """Rain that really fell over `points` on a past day, hour by hour (for the 2018 replay)."""
    _check_points(points)
    d = date.fromisoformat(day) if isinstance(day, str) else day
    if d >= date.today():
        raise ToolError("rain_history is for past days only; use rain_forecast")

    start = datetime(d.year, d.month, d.day)
    payload = http_json("GET", ARCHIVE_URL, params=_params(points, d.isoformat(), d.isoformat()))
    return _summarise(payload, start, start + timedelta(days=1))
