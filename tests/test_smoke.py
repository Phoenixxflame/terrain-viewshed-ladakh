#!/usr/bin/env python3
"""
Smoke tests for the terrain viewshed / flight-corridor pipeline. Run after
run_all.sh:

    python -m pytest tests/ -q      # or:  python tests/test_smoke.py

The product here is DETERMINISM, so besides checking every output's contract
(grid/CRS, binary viewshed, corridor CSV integrity, metrics present and sane)
these tests re-derive the visibility results and assert they reproduce exactly:
line-of-sight verdicts match the recorded ones, the DEM-sweep viewshed is
bit-identical across runs, and clearance = altitude − terrain to the metre.
"""
import json
import os
import sys

import numpy as np
import rasterio

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import (  # noqa: E402
    read_raster, to_utm, line_of_sight, sweep_viewshed, xy_to_rowcol,
    sample_along_line)


def _metrics():
    return json.load(open(C.METRICS_JSON))


def test_analysis_grid():
    assert os.path.exists(C.DEM)
    with rasterio.open(C.DEM) as src:
        assert src.crs.to_epsg() == 32643, f"CRS {src.crs} != 32643"
        assert abs(src.res[0] - C.TARGET_RES) < 1e-6


def test_viewshed_binary():
    assert os.path.exists(C.VIEWSHED)
    with rasterio.open(C.VIEWSHED) as src:
        assert src.crs.to_epsg() == 32643
        a = src.read(1)
        codes = set(np.unique(a).tolist()) - {src.nodata}
        assert codes.issubset({0, 1}), f"viewshed not binary: {codes}"
        assert (a == 1).any(), "viewshed has no visible cells"


def test_viewshed_stats_sane():
    vm = _metrics()["viewshed"]
    assert vm["visible_area_km2"] > 0
    assert 0 < vm["pct_of_range_visible"] <= 100
    assert 0 <= vm["pct_of_aoi_visible"] <= 100
    assert vm["observer_eye_elev_m"] > vm["observer_ground_elev_m"]
    assert "qgis_process" in vm["viewshed_provider"] or "numpy" in vm["viewshed_provider"]


def test_sightlines_present_and_mixed():
    fc = json.load(open(C.SIGHTLINES_GEOJSON))
    feats = fc["features"]
    assert len(feats) == len(C.TARGETS)
    sm = _metrics()["sightlines"]
    assert sm["n_visible"] + sm["n_obstructed"] == sm["n_targets"] == len(C.TARGETS)
    # this study area is designed to give a clear/obstructed mix
    assert sm["n_visible"] >= 1 and sm["n_obstructed"] >= 1


def test_line_of_sight_deterministic():
    """Re-derive every LOS verdict; it must reproduce the recorded result."""
    dem, prof = read_raster(C.DEM)
    obs_xy = C.observer_xy()
    recorded = {t["name"]: t["visible"] for t in _metrics()["sightlines"]["targets"]}
    for t in C.TARGETS:
        txy = to_utm(t["lon"], t["lat"], C.SOURCE_CRS, C.TARGET_CRS)
        los = line_of_sight(dem, prof["transform"], obs_xy, txy,
                            C.OBSERVER_HEIGHT_M, t["height"], C.TARGET_RES,
                            C.EARTH_RADIUS_M, C.REFRACTION_K)
        assert los["visible"] == recorded[t["name"]], (
            f"LOS for {t['name']} not reproducible")


def test_sweep_viewshed_bit_identical():
    """The DEM-based viewshed fallback is fully deterministic."""
    dem, prof = read_raster(C.DEM)
    obs_xy = C.observer_xy()
    r, c = xy_to_rowcol(prof["transform"], *obs_xy)
    kw = dict(obs_h=C.OBSERVER_HEIGHT_M, tgt_h=C.TARGET_HEIGHT_M,
              max_radius_px=4000 / C.TARGET_RES, res_m=C.TARGET_RES,
              n_azimuths=180, earth_r=C.EARTH_RADIUS_M, k=C.REFRACTION_K)
    a = sweep_viewshed(dem, (r, c), **kw)
    b = sweep_viewshed(dem, (r, c), **kw)
    assert np.array_equal(a, b), "sweep viewshed not reproducible"
    assert a.max() == 1


def test_corridor_profile_integrity():
    import pandas as pd
    df = pd.read_csv(C.CORRIDOR_CSV)
    cs = _metrics()["corridor"]
    assert len(df) == cs["n_samples"] > 10
    # clearance must equal altitude − terrain to the metre
    recomputed = cs["flight_alt_msl_m"] - df["terrain_m"].values
    assert np.allclose(recomputed, df["clearance_m"].values, atol=0.11)
    # recorded minimum matches the CSV
    assert abs(df["clearance_m"].min() - cs["min_clearance_m"]) < 0.11
    # the below-margin flag is consistent with the margin
    below = df["clearance_m"].values < C.SAFETY_MARGIN_M
    assert np.array_equal(below, df["below_margin"].values.astype(bool))


def test_corridor_sampling_deterministic():
    """Re-sampling the DEM along the corridor reproduces the terrain column."""
    import pandas as pd
    dem, prof = read_raster(C.DEM)
    pts = [to_utm(lon, lat, C.SOURCE_CRS, C.TARGET_CRS) for lon, lat in C.CORRIDOR]
    _, _, _, terr = sample_along_line(dem, prof["transform"], pts, C.CORRIDOR_STEP_M)
    df = pd.read_csv(C.CORRIDOR_CSV)
    assert np.allclose(np.round(terr, 1), df["terrain_m"].values, atol=0.11)


def test_violations_match_metrics():
    fc = json.load(open(C.VIOLATIONS_GEOJSON))
    cs = _metrics()["corridor"]
    assert len(fc["features"]) == cs["n_violation_segments"]
    for f in fc["features"]:
        assert f["properties"]["min_clearance_m"] < C.SAFETY_MARGIN_M


def test_web_map_non_empty():
    idx = os.path.join(C.WEB, "index.html")
    assert os.path.exists(idx) and os.path.getsize(idx) > 0
    assert "leaflet" in open(idx, encoding="utf-8").read().lower()


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as e:
                failures += 1
                print(f"FAIL {name}: {e}")
            except Exception as e:  # noqa: BLE001
                failures += 1
                print(f"ERROR {name}: {e}")
    print(f"\n{'OK' if failures == 0 else 'FAILURES: ' + str(failures)}")
    sys.exit(1 if failures else 0)
