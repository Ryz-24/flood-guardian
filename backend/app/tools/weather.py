"""Weather tools: how much rain falls on a set of points, from Open-Meteo.

Online, Open-Meteo often refuses (its free limit is per internet address, and hosting services share
addresses): the forecast, the weather page and the heights then come from the backups in
weather_backup.py, and their answers say so ("answered_by", and the envelope's "source")."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from app.tools.common import AMMAN, ToolError, http_json, tool
from app.tools.weather_backup import met_now, met_rain, topo_heights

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

    try:                                   # no retries: a refusal goes straight to the backup
        payload = http_json("GET", FORECAST_URL, retries=0,
                            params=_params(points, start.date().isoformat(), end.date().isoformat()))
        return _summarise(payload, start, end)
    except ToolError as first:
        try:
            return met_rain(points, start, end)
        except ToolError as second:
            raise ToolError(f"{first}; backup met.no: {second}")


@tool("open-meteo archive")
def rain_history(points, day) -> dict:
    """Rain that really fell over `points` on a past day, hour by hour."""
    _check_points(points)
    d = date.fromisoformat(day) if isinstance(day, str) else day
    if d >= date.today():
        raise ToolError("rain_history is for past days only; use rain_forecast")

    start = datetime(d.year, d.month, d.day)
    payload = http_json("GET", ARCHIVE_URL, params=_params(points, d.isoformat(), d.isoformat()))
    return _summarise(payload, start, start + timedelta(days=1))

# ---------------------------------------------------------------------------
# Ensemble: about 40 versions of the same forecast, to know how sure it is.

ENSEMBLE_URL = "https://ensemble-api.open-meteo.com/v1/ensemble"
ENSEMBLE_MODEL = "icon_seamless"
ENSEMBLE_MAX_DAYS = 7


def _member_series(locations, key: str, start: datetime, end: datetime) -> list[float]:
    """One member's rain, hour by hour, averaged over the points, only inside the trip window.
    Hours where every point is null are skipped."""
    times = locations[0]["hourly"]["time"]
    series = []
    for i, t in enumerate(times):
        if start <= datetime.fromisoformat(t) < end:
            values = [loc["hourly"][key][i] for loc in locations if loc["hourly"][key][i] is not None]
            if values:
                series.append(sum(values) / len(values))
    return series


@tool("open-meteo ensemble")
def rain_ensemble(points, start, end, threshold_3h_mm: float = 10.0) -> dict:
    """How many forecast versions expect at least `threshold_3h_mm` of rain in 3 hours?"""
    _check_points(points)
    start, end = _to_local(start), _to_local(end)
    if end <= start:
        raise ToolError("the end time must be after the start time")
    if start.date() > date.today() + timedelta(days=ENSEMBLE_MAX_DAYS):
        raise ToolError(f"too far ahead: the ensemble only reaches {ENSEMBLE_MAX_DAYS} days")

    params = _params(points, start.date().isoformat(), end.date().isoformat())
    params["models"] = ENSEMBLE_MODEL
    payload = http_json("GET", ENSEMBLE_URL, params=params)
    locations = payload if isinstance(payload, list) else [payload]

    keys = [k for k in locations[0]["hourly"] if k.startswith("precipitation")]
    if not keys:
        raise ToolError("the ensemble answer had no rain data")

    peaks = []                                   # each member's wettest 3 hours
    for key in keys:
        series = _member_series(locations, key, start, end)
        if series:
            peaks.append(_max_window(series, 3))
    if not peaks:
        raise ToolError("no hours of ensemble data in the requested time window")

    peaks.sort()
    above = sum(1 for p in peaks if p >= threshold_3h_mm)
    return {
        "members": len(peaks),
        "threshold_3h_mm": threshold_3h_mm,
        "share_above": round(above / len(peaks), 2),    # 0.0 = none of them, 1.0 = all of them
        "median_max_3h_mm": peaks[len(peaks) // 2],      # the middle member's wettest 3 hours
        "highest_max_3h_mm": peaks[-1],                  # the worst case
    }

# ---------------------------------------------------------------------------
# Elevation: height above sea level, used to find high ground (exits).

ELEVATION_URL = "https://api.open-meteo.com/v1/elevation"


@tool("open-meteo elevation")
def elevation(points) -> dict:
    """Height above sea level in metres for each point, in the same order as `points`.
    Near the Dead Sea the numbers are negative (about -430 m), which is normal."""
    _check_points(points)
    try:
        payload = http_json("GET", ELEVATION_URL, retries=0, params={
            "latitude": ",".join(str(lat) for lat, _ in points),
            "longitude": ",".join(str(lon) for _, lon in points),
        })
        heights = payload.get("elevation")
        if not heights or len(heights) != len(points):
            raise ToolError("the service returned a different number of heights than points")
        return {"elevations_m": [round(h, 1) for h in heights]}
    except ToolError as first:
        try:
            return topo_heights(points)
        except ToolError as second:
            raise ToolError(f"{first}; backup opentopodata: {second}")


# ---------------------------------------------------------------------------
# Weather now: the conditions and the week ahead for one place (the Weather page and the Dashboard card).

WEATHER_DAYS = 7


@tool("open-meteo forecast")
def weather_now(lat: float, lon: float, days: int = WEATHER_DAYS) -> dict:
    """Current temperature, humidity, wind and conditions, plus each day's rain and temperatures."""
    _check_points([(lat, lon)])
    if not 1 <= days <= MAX_DAYS_AHEAD:
        raise ToolError(f"days must be between 1 and {MAX_DAYS_AHEAD}")
    try:
        payload = http_json("GET", FORECAST_URL, retries=0, params={
            "latitude": lat, "longitude": lon, "timezone": "Asia/Amman", "forecast_days": days,
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code,precipitation",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum",
        })
        now, daily = payload.get("current") or {}, payload.get("daily") or {}
        if "temperature_2m" not in now or not daily.get("time"):
            raise ToolError("the forecast answer had no current conditions")
    except ToolError as first:
        try:
            return met_now(lat, lon, days)
        except ToolError as second:
            raise ToolError(f"{first}; backup met.no: {second}")
    return {
        "current": {
            "time": now.get("time"),
            "temperature_c": now.get("temperature_2m"),
            "feels_like_c": now.get("apparent_temperature"),
            "humidity_percent": now.get("relative_humidity_2m"),
            "wind_kmh": now.get("wind_speed_10m"),
            "rain_mm": now.get("precipitation"),
            "weather_code": now.get("weather_code"),     # WMO code: 0 clear ... 61-65 rain ... 95-99 thunderstorm
        },
        "daily": [
            {"date": d, "weather_code": code, "max_c": hi, "min_c": lo, "rain_mm": rain}
            for d, code, hi, lo, rain in zip(daily["time"], daily.get("weather_code", []), daily.get("temperature_2m_max", []),
                                             daily.get("temperature_2m_min", []), daily.get("precipitation_sum", []))
        ],
    }
