"""Cut the big HydroSHEDS files down to Jordan and the land that drains into Jordan.

Run it once, from the backend folder:
    python scripts/prepare_basins.py

Reads  (big, never in git): data/raw/hybas_eu_lev12_v1c.shp
                            data/raw/HydroRIVERS_v10_eu_shp/HydroRIVERS_v10_eu.shp
Writes (small):             data/processed/jordan_hydro.gpkg  (two layers: "basins" and "rivers")

Data: HydroSHEDS - HydroBASINS v1c and HydroRIVERS v1.0 (Lehner & Grill, 2013),
https://www.hydrosheds.org - free for educational and commercial use.
"""

import sys
import time
from pathlib import Path

import pyogrio

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))            # so that "app" can be imported when run as a script
from app.tools.basins import everything_upstream  # noqa: E402  (same upstream walk as the tool)

RAW = BACKEND / "data" / "raw"
BASINS_SHP = RAW / "hybas_eu_lev12_v1c.shp"
RIVERS_SHP = RAW / "HydroRIVERS_v10_eu_shp" / "HydroRIVERS_v10_eu.shp"
OUT = BACKEND / "data" / "processed" / "jordan_hydro.gpkg"

# Boxes are (west, south, east, north) in degrees.
JORDAN_BOX = (34.85, 29.15, 39.35, 33.40)   # a box around Jordan
READ_BOX = (33.0, 26.0, 44.0, 36.0)         # wider: Jordan plus every place whose water can reach it
RIVERS_BOX = (34.75, 29.05, 39.45, 33.50)   # Jordan box plus a small margin

BASIN_COLUMNS = ["HYBAS_ID", "NEXT_DOWN", "SUB_AREA", "UP_AREA", "ENDO"]
RIVER_COLUMNS = ["HYRIV_ID", "NEXT_DOWN", "LENGTH_KM", "UPLAND_SKM", "ORD_STRA"]


def main() -> None:
    for f in (BASINS_SHP, RIVERS_SHP):
        if not f.exists():
            raise SystemExit(f"Missing {f}\nDownload and unzip it into data/raw first.")
    start = time.time()

    # 1. The whole basins TABLE, without shapes (fast): which basin flows into which.
    table = pyogrio.read_dataframe(BASINS_SHP, columns=["HYBAS_ID", "NEXT_DOWN"], read_geometry=False)
    next_down = dict(zip(table["HYBAS_ID"], table["NEXT_DOWN"]))
    print(f"1. basins table read: {len(table)} basins")

    # 2. Basin SHAPES in the wide box; the seeds are the ones touching the Jordan box.
    basins = pyogrio.read_dataframe(BASINS_SHP, columns=BASIN_COLUMNS, bbox=READ_BOX)
    w, s, e, n = JORDAN_BOX
    seeds = set(basins.cx[w:e, s:n]["HYBAS_ID"])
    keep = everything_upstream(seeds, next_down)
    missing = keep - set(basins["HYBAS_ID"])
    if missing:
        raise SystemExit(f"{len(missing)} upstream basins are outside READ_BOX - make READ_BOX bigger.")
    basins = basins[basins["HYBAS_ID"].isin(keep)].reset_index(drop=True)
    print(f"2. basins kept: {len(basins)} ({len(seeds)} touch Jordan, {len(basins) - len(seeds)} more are upstream)")

    # 3. River lines near Jordan (the backup for when Overpass is down).
    rivers = pyogrio.read_dataframe(RIVERS_SHP, columns=RIVER_COLUMNS, bbox=RIVERS_BOX)
    print(f"3. river lines kept: {len(rivers)}")

    # 4. Save both as layers of one small GeoPackage file.
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pyogrio.write_dataframe(basins, OUT, layer="basins", driver="GPKG")
    pyogrio.write_dataframe(rivers, OUT, layer="rivers", driver="GPKG")

    bw, bs, be, bn = basins.total_bounds
    print(f"4. saved {OUT.relative_to(BACKEND)}: {OUT.stat().st_size / 1e6:.1f} MB, layers {[l[0] for l in pyogrio.list_layers(OUT)]}")
    print(f"   basins cover west {bw:.2f}, south {bs:.2f}, east {be:.2f}, north {bn:.2f}; "
          f"total area {basins['SUB_AREA'].sum():,.0f} km2")
    print(f"   done in {time.time() - start:.0f} s")


if __name__ == "__main__":
    main()
