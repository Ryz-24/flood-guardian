import pytest

from shapely.geometry import LineString

from app.tools import waterways
from app.tools.basins import GPKG
from app.tools.common import ToolError
from app.tools.waterways import _crossing_points, _read_overpass_answer, _thin, _to_metres, road_crossings, waterways_near

# The backup tests read the local HydroSHEDS file (no internet). Without it they show "skipped".
needs_file = pytest.mark.skipif(not GPKG.exists(), reason="run  python scripts/prepare_basins.py  first")


def skip_if_overpass_is_down(r: dict) -> None:
    """The live tests check the OVERPASS path. If every Overpass server is down, the tool answers from
    the local backup (tested offline below) or fails - either way Overpass can't be checked now: skip."""
    if not r["ok"] and r["error"].startswith("all Overpass servers failed"):
        pytest.skip("Overpass is down right now: " + r["error"][:150])
    if r["ok"] and r["data"]["answered_by"] != waterways.OVERPASS_NAME:
        pytest.skip("Overpass is down right now, so the local backup answered instead")


@pytest.fixture
def overpass_down(monkeypatch):
    """Pretend every Overpass server is down (only inside the test that asks for this)."""
    def broken(query):
        raise ToolError("all Overpass servers failed: pretend, for the test")
    monkeypatch.setattr(waterways, "_overpass", broken)

def test_to_metres_one_hundredth_degree_of_latitude_is_about_1105_m():
    to_m = _to_metres(31.5)
    (_, y1), (_, y2) = to_m(31.50, 35.5), to_m(31.51, 35.5)
    assert 1100 < (y2 - y1) < 1110


def test_bad_input_gives_ok_false_without_internet():
    assert waterways_near([])["ok"] is False
    assert waterways_near([(31.5, 35.5)], radius_m=5)["ok"] is False


@pytest.mark.live
def test_mujib_bridge_is_next_to_a_wadi_and_the_airport_is_not():
    r = waterways_near([(31.4665, 35.5740), (31.7225, 35.9932)], radius_m=500)   # Mujib bridge, Queen Alia airport
    skip_if_overpass_is_down(r)
    assert r["ok"] is True, r
    mujib, airport = r["data"]["points"]
    assert mujib["in_wadi"] is True
    assert airport["in_wadi"] is False
    print("\nMujib bridge →", mujib["waterway_name"], mujib["waterway_type"], mujib["distance_m"], "m")

def test_crossing_points_finds_where_two_lines_meet():
    road = LineString([(0, 0), (100, 0)])            # a straight road, in metres
    wadi = LineString([(50, -10), (50, 10)])         # a wadi crossing it in the middle
    river_beside = LineString([(0, 5), (100, 5)])    # a stream running beside the road, never crossing
    [p] = _crossing_points(road, wadi)
    assert (p.x, p.y) == (50, 0)
    assert _crossing_points(road, river_beside) == []


def test_thin_keeps_the_last_point_and_stays_small():
    line = [(31.0 + i / 10000, 35.5) for i in range(1001)]
    thin = _thin(line, max_points=200)
    assert len(thin) <= 201
    assert thin[-1] == line[-1]


def test_road_crossings_bad_input_without_internet():
    assert road_crossings([])["ok"] is False
    assert road_crossings([(31.5, 35.5)])["ok"] is False


@pytest.mark.live
def test_dead_sea_road_crosses_wadi_mujib():
    r = road_crossings([(31.490, 35.578), (31.440, 35.565)])     # north → south along the Dead Sea shore
    skip_if_overpass_is_down(r)
    assert r["ok"] is True, r
    names = [c["waterway_name"] for c in r["data"]["crossings"]]
    assert any("موجب" in n or "Mujib" in n for n in names), names
    for c in r["data"]["crossings"]:
        print("\n", c["km_from_start"], "km →", c["waterway_name"], "|", c["kind"])

def test_read_overpass_answer_handles_json_wrapped_json_and_errors():
    from app.tools.common import ToolError
    assert _read_overpass_answer('{"elements": []}') == {"elements": []}
    wrapped = '<html><body><pre>{"elements": [{"type": "way"}]}</pre></body></html>'
    assert _read_overpass_answer(wrapped) == {"elements": [{"type": "way"}]}
    broken = '<html><p><strong>Error</strong>: runtime error: database missing</p></html>'
    with pytest.raises(ToolError, match="database missing"):
        _read_overpass_answer(broken)



# --- The local backup (HydroRIVERS), with Overpass pretend-down. No internet needed. ---

@needs_file
def test_backup_finds_wadi_mujib(overpass_down):
    r = waterways_near([(31.44513, 35.70185)])         # a point on Wadi Mujib
    assert r["ok"] is True, r
    d = r["data"]
    assert d["answered_by"] == waterways.LOCAL_NAME
    assert "Overpass was down" in d["note"]
    [p] = d["points"]
    assert p["in_wadi"] is True and p["upland_km2"] >= 10
    print(f"\nbackup: Wadi Mujib line {p['distance_m']} m away, draining {p['upland_km2']} km2")


@needs_file
def test_backup_finds_the_mujib_crossing_on_the_dead_sea_road(overpass_down):
    r = road_crossings([(31.490, 35.578), (31.440, 35.565)])
    assert r["ok"] is True, r
    d = r["data"]
    assert d["answered_by"] == waterways.LOCAL_NAME
    assert d["count"] >= 1
    assert all(c["kind"] == "unknown" for c in d["crossings"])   # the backup knows no bridges or fords
    for c in d["crossings"]:
        print(f"\nbackup: {c['km_from_start']} km -> drainage line, {c['upland_km2']} km2 upstream")


@needs_file
def test_backup_refuses_places_outside_jordan(overpass_down):
    r = waterways_near([(30.04, 31.24)])               # Cairo
    assert r["ok"] is False
    assert "all Overpass servers failed" in r["error"] and "outside the local backup map" in r["error"]


def test_backup_file_missing_names_both_problems(overpass_down, monkeypatch, tmp_path):
    monkeypatch.setattr(waterways, "GPKG", tmp_path / "missing.gpkg")
    monkeypatch.setattr(waterways, "_rivers", None)
    r = waterways_near([(31.5, 35.5)])
    assert r["ok"] is False
    assert "all Overpass servers failed" in r["error"] and "local river file is missing" in r["error"]
