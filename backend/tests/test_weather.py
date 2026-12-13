import pytest

from app.tools.weather import _max_window, _summarise, elevation, rain_ensemble, rain_forecast, rain_history

def test_max_window_finds_the_wettest_hours():
    assert _max_window([0, 2, 5, 1, 0], 3) == 8
    assert _max_window([1, 1], 3) == 2


def test_summarise_averages_points_and_keeps_only_the_trip_hours():
    from datetime import datetime
    fake_answer = [   # what Open-Meteo sends for 2 points (written by hand, test only)
        {"hourly": {"time": ["2026-12-12T08:00", "2026-12-12T09:00", "2026-12-12T10:00"], "precipitation": [9, 2, 4]}},
        {"hourly": {"time": ["2026-12-12T08:00", "2026-12-12T09:00", "2026-12-12T10:00"], "precipitation": [9, 4, 6]}},
    ]
    d = _summarise(fake_answer, datetime(2026, 12, 12, 9), datetime(2026, 12, 12, 11))
    assert [h["mm"] for h in d["hourly"]] == [3.0, 5.0]   # 08:00 is outside the trip
    assert d["total_mm"] == 8.0
    assert d["points"] == 2


def test_bad_input_gives_ok_false_without_internet():
    assert rain_forecast([], "2026-12-12T09:00", "2026-12-12T15:00")["ok"] is False
    assert rain_forecast([(500, 35)], "2026-12-12T09:00", "2026-12-12T15:00")["ok"] is False
    assert rain_history([(31.6, 35.6)], "2999-01-01")["ok"] is False


@pytest.mark.live
def test_real_forecast_for_two_points():
    from datetime import datetime, timedelta
    start = datetime.now().replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    r = rain_forecast([(31.62, 35.59), (31.70, 35.80)], start, start + timedelta(hours=6))
    assert r["ok"] is True, r
    assert r["source"] == "open-meteo forecast"
    assert len(r["data"]["hourly"]) == 6
    assert r["data"]["points"] == 2


@pytest.mark.live
def test_real_history_for_the_2018_dead_sea_flood():
    r = rain_history([(31.62, 35.59), (31.70, 35.80)], "2018-10-25")
    assert r["ok"] is True, r
    assert len(r["data"]["hourly"]) == 24
    print("\n25 Oct 2018:", r["data"]["total_mm"], "mm total, wettest 3 h:", r["data"]["max_3h_mm"], "mm")

def test_ensemble_bad_input_gives_ok_false_without_internet():
    assert rain_ensemble([], "2026-12-12T09:00", "2026-12-12T15:00")["ok"] is False


@pytest.mark.live
def test_real_ensemble_for_two_points():
    from datetime import datetime, timedelta
    start = datetime.now().replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    r = rain_ensemble([(31.62, 35.59), (31.70, 35.80)], start, start + timedelta(hours=12), threshold_3h_mm=5)
    assert r["ok"] is True, r
    d = r["data"]
    assert d["members"] >= 10
    assert 0 <= d["share_above"] <= 1
    print("\nEnsemble:", d)

def test_elevation_bad_input_gives_ok_false_without_internet():
    assert elevation([])["ok"] is False
    assert elevation([(31.6, 999)])["ok"] is False


@pytest.mark.live
def test_real_elevation_madaba_is_far_above_the_dead_sea():
    r = elevation([(31.716, 35.794), (31.55, 35.53)])     # Madaba, Dead Sea shore
    assert r["ok"] is True, r
    madaba, dead_sea = r["data"]["elevations_m"]
    assert dead_sea < 0                  # below sea level
    assert madaba - dead_sea > 500       # the drop that makes these wadis dangerous
    print("\nMadaba:", madaba, "m   Dead Sea shore:", dead_sea, "m")

