"""Tests for weather_now: a pretend Open-Meteo answer offline, the real one live."""
import pytest

from app.tools import weather
from app.tools.weather import weather_now

ANSWER = {"current": {"time": "2026-12-14T17:00", "temperature_2m": 14.2, "apparent_temperature": 12.9,
                      "relative_humidity_2m": 71, "wind_speed_10m": 13.4, "weather_code": 61, "precipitation": 0.4},
          "daily": {"time": ["2026-12-14", "2026-12-15"], "weather_code": [61, 3], "temperature_2m_max": [16.1, 17.0],
                    "temperature_2m_min": [8.2, 9.0], "precipitation_sum": [3.1, 0.0]}}


def test_current_conditions_and_days_are_read(monkeypatch):
    asked = {}
    monkeypatch.setattr(weather, "http_json", lambda method, url, params, **kw: asked.update(params) or ANSWER)
    d = weather_now(31.95, 35.91)["data"]
    assert d["current"] == {"time": "2026-12-14T17:00", "temperature_c": 14.2, "feels_like_c": 12.9, "humidity_percent": 71,
                            "wind_kmh": 13.4, "rain_mm": 0.4, "weather_code": 61}
    assert d["daily"][0] == {"date": "2026-12-14", "weather_code": 61, "max_c": 16.1, "min_c": 8.2, "rain_mm": 3.1}
    assert asked["timezone"] == "Asia/Amman" and asked["forecast_days"] == 7


def test_bad_input_and_empty_answers(monkeypatch):
    assert weather_now(95, 35)["ok"] is False
    assert weather_now(31.9, 35.9, days=40)["ok"] is False
    monkeypatch.setattr(weather, "http_json", lambda method, url, params, **kw: {"current": {}})
    def backup_fails(*a):
        raise weather.ToolError("TEST backup down")
    monkeypatch.setattr(weather, "met_now", backup_fails)                 # no real MET Norway in offline tests
    r = weather_now(31.9, 35.9)
    assert r["ok"] is False and "TEST backup down" in r["error"]


@pytest.mark.live
def test_real_weather_in_amman():
    r = weather_now(31.9539, 35.9106)
    assert r["ok"] is True, r
    c = r["data"]["current"]
    print(f"\nAmman now: {c['temperature_c']} °C (feels {c['feels_like_c']}), humidity {c['humidity_percent']}%, "
          f"wind {c['wind_kmh']} km/h, code {c['weather_code']}; next 7 days rain: {[d['rain_mm'] for d in r['data']['daily']]}")
    assert -10 < c["temperature_c"] < 50 and len(r["data"]["daily"]) == 7
