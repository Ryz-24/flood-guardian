"""Tests for road_routes and maps_link. Offline tests give the tool a small made-up ORS answer
(inside the test only). Live tests ask the real OpenRouteService (need ORS_API_KEY in .env)."""
import pytest

from app import config
from app.tools import routes
from app.tools.common import ToolError
from app.tools.routes import _straight_km, latlon_points, maps_link, pin_link, road_routes

AMMAN, MUJIB, AQABA = (31.9539, 35.9106), (31.4665, 35.5740), (29.5320, 35.0063)


def fake_route(minutes, km):
    return {"type": "Feature", "properties": {"summary": {"duration": minutes * 60, "distance": km * 1000}},
            "geometry": {"type": "LineString", "coordinates": [[35.91, 31.95], [35.57, 31.47]]}}


@pytest.fixture
def fake_ors(monkeypatch):
    """Replace OpenRouteService with a list of answers; remembers every request body."""
    state = {"answers": [], "bodies": []}

    def fake_http_json(method, url, **kwargs):
        state["bodies"].append(dict(kwargs["json"]))         # a copy: the tool may change its body afterwards
        answer = state["answers"].pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(routes, "http_json", fake_http_json)
    monkeypatch.setattr(routes.config, "get", lambda name, default="": "test-key" if name == "ORS_API_KEY" else default)
    return state


def test_straight_distance_amman_to_aqaba_is_about_270_km():
    assert 260 < _straight_km(AMMAN, AQABA) < 285


def test_maps_link_is_a_google_directions_link():
    link = maps_link(AMMAN, MUJIB, waypoints=[(31.70, 35.80)])
    assert link.startswith("https://www.google.com/maps/dir/?api=1&")
    assert "origin=31.953900%2C35.910600" in link and "destination=31.466500%2C35.574000" in link
    assert "waypoints=31.700000%2C35.800000" in link and "travelmode=driving" in link
    with pytest.raises(ValueError):
        maps_link(AMMAN, MUJIB, waypoints=[AMMAN] * 4)
    with pytest.raises(ValueError):
        maps_link(AMMAN, MUJIB, mode="flying")


def test_latlon_points_flips_geojson_order():
    assert latlon_points({"type": "LineString", "coordinates": [[35.9, 31.9], [35.5, 31.4, 120.0]]}) == [(31.9, 35.9), (31.4, 35.5)]


def test_short_trip_asks_for_alternatives_and_sorts_fastest_first(fake_ors):
    fake_ors["answers"] = [{"features": [fake_route(70, 60), fake_route(55, 58)]}]
    r = road_routes(AMMAN, MUJIB)
    assert r["ok"] is True, r
    assert fake_ors["bodies"][0]["alternative_routes"]["target_count"] == 3
    assert fake_ors["bodies"][0]["coordinates"][0] == [35.9106, 31.9539]           # [lon, lat] for ORS
    assert [(x["id"], x["duration_min"]) for x in r["data"]["routes"]] == [("r1", 55), ("r2", 70)]


def test_near_identical_routes_count_once(fake_ors):
    fake_ors["answers"] = [{"features": [fake_route(67, 83.3), fake_route(91, 91.4), fake_route(91, 91.4)]}]
    d = road_routes(AMMAN, MUJIB)["data"]
    assert d["count"] == 2 and d["dropped_duplicates"] == 1
    assert [x["id"] for x in d["routes"]] == ["r1", "r2"]


def test_long_trip_asks_for_one_route(fake_ors):
    fake_ors["answers"] = [{"features": [fake_route(240, 330)]}]
    r = road_routes(AMMAN, AQABA)
    assert r["ok"] is True and "alternative_routes" not in fake_ors["bodies"][0]
    assert "only one route" in r["data"]["note"]


def test_road_longer_than_100_km_falls_back_to_one_route(fake_ors):
    fake_ors["answers"] = [ToolError("HTTP 400: ... exceed the server configuration limits ..."),
                           {"features": [fake_route(100, 104)]}]
    r = road_routes(AMMAN, (31.40, 35.95))          # straight line about 62 km, but a long winding road
    assert r["ok"] is True and r["data"]["count"] == 1 and "longer than 100 km" in r["data"]["note"]


def test_no_road_near_the_point_asks_again_with_the_widest_search_and_says_how_far(fake_ors):
    no_road = ToolError('HTTP 404: {"error":{"code":2010,"message":"Could not find routable point within a radius '
                        'of 350.0 meters of specified coordinate 1: 35.6000000 31.4000000."}}')
    route = fake_route(80, 70)
    route["geometry"]["coordinates"] = [[35.9106, 31.9539], [35.60, 31.42]]      # ends ~2.2 km from the point
    fake_ors["answers"] = [no_road, {"features": [route]}]
    r = road_routes(AMMAN, (31.40, 35.60))
    assert r["ok"] is True and "radiuses" not in fake_ors["bodies"][0]
    assert fake_ors["bodies"][1]["radiuses"] == [-1, -1]
    assert r["data"]["road_gap_km"] == {"start_km": 0.0, "destination_km": 2.2} and "on foot" in r["data"]["note"]


def test_a_road_more_than_15_km_away_is_no_route(fake_ors):
    no_road = ToolError("HTTP 404: code 2010 could not find routable point")
    route = fake_route(300, 250)
    route["geometry"]["coordinates"] = [[35.9106, 31.9539], [37.20, 30.85]]      # ~43 km from the point
    fake_ors["answers"] = [no_road, {"features": [route]}]
    r = road_routes(AMMAN, (30.849, 37.641))
    assert r["ok"] is False and "nearest road is" in r["error"]


def test_bad_input_and_missing_key(monkeypatch):
    assert road_routes((95, 35), MUJIB)["ok"] is False
    assert road_routes(AMMAN, MUJIB, alternatives=5)["ok"] is False
    monkeypatch.setattr(routes.config, "get", lambda name, default="": default)
    r = road_routes(AMMAN, MUJIB)
    assert r["ok"] is False and "ORS_API_KEY" in r["error"]


needs_key = pytest.mark.skipif(not config.get("ORS_API_KEY"), reason="ORS_API_KEY is empty in .env")


@pytest.mark.live
@needs_key
def test_real_routes_amman_to_wadi_mujib():
    r = road_routes(AMMAN, MUJIB)
    assert r["ok"] is True, r
    for x in r["data"]["routes"]:
        print(f"\n{x['id']}: {x['duration_min']} min, {x['distance_km']} km, {len(x['line']['coordinates'])} points")
    assert 1 <= r["data"]["count"] <= 3
    assert all(30 < x["distance_km"] < 150 for x in r["data"]["routes"])


@pytest.mark.live
@needs_key
def test_real_route_amman_to_aqaba_is_one_long_route():
    r = road_routes(AMMAN, AQABA)
    assert r["ok"] is True, r
    [x] = r["data"]["routes"]
    print(f"\nAmman → Aqaba: {x['duration_min']} min, {x['distance_km']} km | {r['data']['note']}")
    assert 280 < x["distance_km"] < 400


def test_pin_link_opens_one_spot():
    assert pin_link((31.4672, 35.5728)) == "https://www.google.com/maps/search/?api=1&query=31.467200%2C35.572800"
    with pytest.raises(ValueError):
        pin_link((95, 35))
