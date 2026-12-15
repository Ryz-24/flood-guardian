"""The backup weather sources (app/tools/weather_backup.py) and when they are used.

Offline: pretend answers shaped like MET Norway's and OpenTopoData's documented formats. Live (-m live):
the real services, to check from your own computer (or online) that they answer.
"""
from datetime import datetime, timedelta

import pytest

from app.tools import weather, weather_backup
from app.tools.common import ToolError
from app.tools.weather import elevation, rain_forecast, weather_now


def met_answer(hourly_mm, six_hour_mm=(), start="2026-12-15T06:00:00Z"):
    """A MET-like forecast: hourly steps first (rain in next_1_hours), then 6-hour steps (next_6_hours)."""
    t0 = datetime.fromisoformat(start.replace("Z", "+00:00"))
    series = []
    for i, mm in enumerate(hourly_mm):
        series.append({"time": (t0 + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "data": {"instant": {"details": {"air_temperature": 10 + i, "relative_humidity": 70, "wind_speed": 5}},
                                "next_1_hours": {"summary": {"symbol_code": "lightrain" if mm else "cloudy"},
                                                 "details": {"precipitation_amount": mm}}}})
    for j, mm in enumerate(six_hour_mm):
        t = t0 + timedelta(hours=len(hourly_mm) + 6 * j)
        series.append({"time": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "data": {"instant": {"details": {"air_temperature": 8}},
                                "next_6_hours": {"summary": {"symbol_code": "rain"}, "details": {"precipitation_amount": mm}}}})
    return {"properties": {"timeseries": series}}


@pytest.fixture
def open_meteo_refuses(monkeypatch):
    def refuse(*a, **k):
        raise ToolError("HTTP 429")
    monkeypatch.setattr(weather, "http_json", refuse)


def test_rain_comes_from_met_norway_when_open_meteo_refuses(open_meteo_refuses, monkeypatch):
    asked = []
    monkeypatch.setattr(weather_backup, "http_json",
                        lambda method, url, params, headers, retries: asked.append((params, headers)) or met_answer([0, 1, 2, 3, 0, 0]))
    # MET's 06:00 UTC = 09:00 Amman. Trip window 09:00-15:00 Amman.
    r = rain_forecast([(31.4672, 35.5728), (31.3, 35.9)], "2026-12-15T09:00:00+03:00", "2026-12-15T15:00:00+03:00")
    assert r["ok"] is True and r["source"] == weather_backup.MET_SOURCE
    d = r["data"]
    assert d["max_3h_mm"] == 6.0 and d["total_mm"] == 6.0 and d["answered_by"] == "met.no (backup)"
    assert d["hourly"][0]["time"] == "2026-12-15T09:00"
    assert asked[0][0] == {"lat": 31.4672, "lon": 35.5728} and "User-Agent" in asked[0][1]


def test_six_hour_totals_are_spread_and_the_answer_says_it_is_less_precise(open_meteo_refuses, monkeypatch):
    monkeypatch.setattr(weather_backup, "http_json", lambda *a, **k: met_answer([0, 0], six_hour_mm=[12]))
    r = rain_forecast([(31.4, 35.6)], "2026-12-15T11:00:00+03:00", "2026-12-15T17:00:00+03:00")
    assert r["ok"] is True and r["data"]["max_3h_mm"] == 6.0 and "less precise" in r["data"]["note"]


def test_both_failing_says_both_reasons(open_meteo_refuses, monkeypatch):
    def down(*a, **k):
        raise ToolError("HTTP 403")
    monkeypatch.setattr(weather_backup, "http_json", down)
    r = rain_forecast([(31.4, 35.6)], "2026-12-15T09:00:00+03:00", "2026-12-15T15:00:00+03:00")
    assert r["ok"] is False and "HTTP 429" in r["error"] and "met.no: HTTP 403" in r["error"]


def test_open_meteo_still_comes_first_when_it_answers(monkeypatch):
    payload = {"hourly": {"time": ["2026-12-15T09:00", "2026-12-15T10:00"], "precipitation": [1.0, 2.0]}}
    monkeypatch.setattr(weather, "http_json", lambda *a, **k: payload)
    monkeypatch.setattr(weather_backup, "http_json", lambda *a, **k: pytest.fail("the backup must not be asked"))
    r = rain_forecast([(31.4, 35.6)], "2026-12-15T09:00", "2026-12-15T11:00")
    assert r["ok"] is True and r["source"] == "open-meteo forecast" and "answered_by" not in r["data"]


def test_the_weather_page_gets_met_norway_when_open_meteo_refuses(open_meteo_refuses, monkeypatch):
    monkeypatch.setattr(weather_backup, "http_json", lambda *a, **k: met_answer([0, 0, 2, 0], six_hour_mm=[0, 6]))
    r = weather_now(31.95, 35.91)
    assert r["ok"] is True, r
    c = r["data"]["current"]
    assert c["temperature_c"] == 10 and c["wind_kmh"] == 18.0 and c["weather_code"] == 3 and c["feels_like_c"] is None
    day = r["data"]["daily"][0]
    # 2 mm at 11:00, then a 6 mm block from 19:00: 5 of its 6 hours are still on the 15th (Amman time)
    assert day["date"] == "2026-12-15" and day["rain_mm"] == 7.0 and day["weather_code"] == 61


def test_heights_come_from_opentopodata_when_open_meteo_refuses(open_meteo_refuses, monkeypatch):
    monkeypatch.setattr(weather_backup, "http_json", lambda method, url, params, retries:
                        {"status": "OK", "results": [{"elevation": 812.4}, {"elevation": -401.0}]})
    r = elevation([(31.716, 35.794), (31.55, 35.53)])
    assert r["ok"] is True and r["data"]["elevations_m"] == [812.4, -401.0] and r["source"] == weather_backup.TOPO_SOURCE


@pytest.mark.parametrize("symbol, code", [("clearsky_day", 0), ("fair_night", 1), ("partlycloudy_day", 2), ("cloudy", 3),
                                          ("fog", 45), ("lightrainshowers_day", 61), ("heavyrain", 65),
                                          ("rainandthunder", 95), (None, None)])
def test_met_pictures_become_the_codes_the_pages_know(symbol, code):
    assert weather_backup._wmo(symbol) == code


@pytest.mark.live
def test_real_met_norway_rain_for_mujib():
    from app.tools.common import AMMAN
    start = datetime.now(AMMAN) + timedelta(hours=2)
    d = weather_backup.met_rain([(31.4672, 35.5728)], start.replace(tzinfo=None), (start + timedelta(hours=6)).replace(tzinfo=None))
    print(f"\nMET Norway, Wadi Mujib, next 6 h: max 3 h {d['max_3h_mm']} mm, total {d['total_mm']} mm")
    assert len(d["hourly"]) >= 5


@pytest.mark.live
def test_real_opentopodata_heights():
    d = weather_backup.topo_heights([(31.716, 35.794), (31.55, 35.53)])
    print(f"\nOpenTopoData: Madaba {d['elevations_m'][0]} m, Dead Sea shore {d['elevations_m'][1]} m")
    assert d["elevations_m"][0] > 500 > d["elevations_m"][1]
