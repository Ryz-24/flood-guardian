"""The Jordan map file (data/processed/jordan_hydro.gpkg): basins and rivers cut from HydroSHEDS.

On our computers it is made once by scripts/prepare_basins.py. Online it can't be made there:
HydroSHEDS refuses downloads from cloud servers (HTTP 403), and its license restricts re-sharing the
data, so the file is never in the public repo. Instead the server fetches OUR copy, when it starts,
from the team's private GitHub repo, with a read-only token (both set in the host's settings):

    MAP_DATA_URL    https://api.github.com/repos/OWNER/flood-guardian-data/contents/jordan_hydro.gpkg
    MAP_DATA_TOKEN  a fine-grained GitHub token: that one repo only, Contents read-only

Without the file the basin and river tools answer with an error, and the agent says it cannot judge
(level 0, "missing sources"): it never guesses.
"""
from __future__ import annotations

import os
import tempfile

import requests

from app import config
from app.tools.basins import GPKG

TIMEOUT_S = 60
SQLITE_START = b"SQLite format 3\x00"          # a GeoPackage is an SQLite file: this is how it begins
SMALLEST_BYTES = 100_000                       # our file is about 6 MB; anything tiny is an error page


def map_data_present() -> bool:
    return GPKG.is_file() and GPKG.stat().st_size >= SMALLEST_BYTES


def ensure_map_data() -> str:
    """Make sure the map file is there. Returns what happened, in one line (also printed in the log)."""
    if map_data_present():
        return "map data: already here"
    url, token = config.get("MAP_DATA_URL").strip(), config.get("MAP_DATA_TOKEN").strip()
    if not url:
        return "map data: MISSING (no file, and MAP_DATA_URL is not set)"
    headers = {"Accept": "application/vnd.github.raw", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        r = requests.get(url, headers=headers, timeout=TIMEOUT_S)
    except requests.RequestException as e:
        return f"map data: MISSING (download failed: {type(e).__name__})"
    if r.status_code != 200:
        return f"map data: MISSING (download answered HTTP {r.status_code})"     # never print the token
    if len(r.content) < SMALLEST_BYTES or not r.content.startswith(SQLITE_START):
        return "map data: MISSING (the download is not a GeoPackage file)"
    GPKG.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=GPKG.parent, delete=False) as tmp:     # whole file, or nothing
        tmp.write(r.content)
    os.replace(tmp.name, GPKG)
    return f"map data: downloaded ({len(r.content) // 1024} KB)"
