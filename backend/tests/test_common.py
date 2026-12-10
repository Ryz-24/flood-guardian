import pytest

from app.tools.common import ToolError, http_json, tool


@tool("test source")
def good():
    return {"x": 1}


@tool("test source")
def known_problem():
    raise ToolError("place not found")


@tool("test source")
def bug():
    return 1 / 0


def test_success_is_wrapped():
    r = good()
    assert r["ok"] is True
    assert r["source"] == "test source"
    assert r["data"] == {"x": 1}
    assert r["fetched_at"].endswith("+03:00")


def test_known_problem_becomes_ok_false():
    r = known_problem()
    assert r == {**r, "ok": False, "error": "place not found"}


def test_unexpected_bug_does_not_crash():
    r = bug()
    assert r["ok"] is False
    assert "ZeroDivisionError" in r["error"]


@pytest.mark.live
def test_real_call_to_open_meteo():
    data = http_json(
        "GET",
        "https://api.open-meteo.com/v1/forecast",
        params={"latitude": 31.62, "longitude": 35.59, "hourly": "precipitation", "forecast_days": 1},
    )
    assert len(data["hourly"]["precipitation"]) == 24


@pytest.mark.live
def test_bad_request_raises_tool_error():
    with pytest.raises(ToolError):
        http_json("GET", "https://api.open-meteo.com/v1/forecast", params={"latitude": 999}, retries=0)
