"""Getting the map file online (app/map_data.py), with a pretend download: no internet."""
import pytest

from app import map_data

GOOD = b"SQLite format 3\x00" + b"TEST" * 50_000


class Answer:
    def __init__(self, status, content=b""):
        self.status_code, self.content = status, content


@pytest.fixture
def place(tmp_path, monkeypatch):
    target = tmp_path / "processed" / "jordan_hydro.gpkg"
    monkeypatch.setattr(map_data, "GPKG", target)
    settings = {"MAP_DATA_URL": "https://api.github.com/repos/TEST/data/contents/jordan_hydro.gpkg",
                "MAP_DATA_TOKEN": "TEST-token"}
    monkeypatch.setattr(map_data.config, "get", lambda name, default="": settings.get(name, default))
    return target, settings


def test_a_file_already_there_is_not_downloaded(place, monkeypatch):
    target, _ = place
    target.parent.mkdir(parents=True)
    target.write_bytes(GOOD)
    monkeypatch.setattr(map_data.requests, "get", lambda *a, **k: pytest.fail("must not download"))
    assert "already" in map_data.ensure_map_data()


def test_downloads_with_the_token_and_saves_the_file(place, monkeypatch):
    target, _ = place
    seen = {}

    def get(url, headers, timeout):
        seen.update(url=url, headers=headers)
        return Answer(200, GOOD)
    monkeypatch.setattr(map_data.requests, "get", get)
    assert "downloaded" in map_data.ensure_map_data()
    assert target.read_bytes() == GOOD and map_data.map_data_present()
    assert seen["headers"]["Authorization"] == "Bearer TEST-token"
    assert seen["headers"]["Accept"] == "application/vnd.github.raw"


@pytest.mark.parametrize("answer, said", [(Answer(404), "HTTP 404"), (Answer(403), "HTTP 403"),
                                          (Answer(200, b"<html>blocked</html>" * 10_000), "not a GeoPackage")])
def test_a_failed_download_leaves_no_file_and_never_shows_the_token(place, monkeypatch, answer, said):
    target, _ = place
    monkeypatch.setattr(map_data.requests, "get", lambda *a, **k: answer)
    message = map_data.ensure_map_data()
    assert said in message and "TEST-token" not in message and not target.exists()


def test_without_an_address_it_says_so(place):
    _, settings = place
    settings["MAP_DATA_URL"] = ""
    assert "MAP_DATA_URL is not set" in map_data.ensure_map_data()
