import pytest

from app.tools.geocode import geocode

JORDAN = {"lat": (29.0, 33.5), "lon": (34.8, 39.4)}     # a box around Jordan


def in_jordan(d: dict) -> bool:
    return JORDAN["lat"][0] <= d["lat"] <= JORDAN["lat"][1] and JORDAN["lon"][0] <= d["lon"] <= JORDAN["lon"][1]


def test_empty_name_gives_ok_false_without_internet():
    assert geocode("")["ok"] is False
    assert geocode("   ")["ok"] is False


@pytest.mark.live
def test_english_name_is_found_in_jordan():
    r = geocode("Madaba")
    assert r["ok"] is True, r
    assert in_jordan(r["data"])
    print("\nMadaba →", r["data"]["lat"], r["data"]["lon"], r["data"]["kind"])


@pytest.mark.live
def test_arabic_name_is_found_in_jordan():
    r = geocode("مادبا")
    assert r["ok"] is True, r
    assert in_jordan(r["data"])
    print("\nمادبا →", r["data"]["name"], r["data"]["kind"])


@pytest.mark.live
def test_unknown_place_is_not_found():
    r = geocode("qqxyzz no such place")
    assert r["ok"] is False
    assert "Jordan" in r["error"]