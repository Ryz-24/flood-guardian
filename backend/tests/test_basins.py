import pytest

from app.tools.basins import GPKG, _spread_points, everything_upstream, upstream_basin

# These tests read the local HydroSHEDS file (no internet). Teammates who haven't made it yet see "skipped".
needs_file = pytest.mark.skipif(not GPKG.exists(), reason="run  python scripts/prepare_basins.py  first")


def test_everything_upstream_walks_the_water_backwards():
    # 3 -> 2 -> 1 -> sea,  4 -> 2,  5 -> sea on its own
    next_down = {1: 0, 2: 1, 3: 2, 4: 2, 5: 0}
    assert everything_upstream({1}, next_down) == {1, 2, 3, 4}
    assert everything_upstream({2}, next_down) == {2, 3, 4}
    assert everything_upstream({3}, next_down) == {3}
    assert everything_upstream({5}, next_down) == {5}


def test_spread_points_starts_at_the_spot_then_goes_far():
    grid = [(31 + i * 0.1, 35 + j * 0.1) for i in range(5) for j in range(5)]   # 5 x 5 points
    picked = _spread_points(grid, 4, first=12)                                # 12 = the middle one
    assert picked[0] == [31.2, 35.2]
    assert len({tuple(p) for p in picked}) == 4                               # 4 different points
    assert picked[1] in ([31.0, 35.0], [31.0, 35.4], [31.4, 35.0], [31.4, 35.4])  # then a far corner


def test_few_points_are_all_returned_with_the_spot_first():
    assert _spread_points([(1, 1), (2, 2), (3, 3)], 10, first=2) == [[3, 3], [1, 1], [2, 2]]


def test_bad_input_gives_ok_false_without_the_file():
    assert upstream_basin(95, 35)["ok"] is False
    assert upstream_basin(31.5, 35.5, samples=0)["ok"] is False


@needs_file
def test_wadi_mujib_drains_a_big_area():
    r = upstream_basin(31.44513, 35.70185)     # on Wadi Mujib (the river point Nominatim gave us)
    assert r["ok"] is True, r
    d = r["data"]
    print(f"\nWadi Mujib: {d['area_km2']} km2 in {d['pieces']} pieces "
          f"(HydroBASINS says {d['hydrobasins_up_area_km2']}), bounds {d['bounds']}")
    assert d["area_km2"] > 1000
    assert abs(d["area_km2"] - d["hydrobasins_up_area_km2"]) <= 0.01 * d["hydrobasins_up_area_km2"]
    assert len(d["sample_points"]) == 20
    w, s, e, n = d["bounds"]
    assert all(s <= lat <= n and w <= lon <= e for lat, lon in d["sample_points"])
    assert d["outline"]["type"] in ("Polygon", "MultiPolygon")


@needs_file
def test_a_place_outside_the_map_is_refused():
    r = upstream_basin(30.04, 31.24)           # Cairo: not in Jordan's drainage
    assert r["ok"] is False
    assert "outside the basin map" in r["error"]
