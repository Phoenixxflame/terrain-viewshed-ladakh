#!/usr/bin/env python3
"""
02_viewshed.py — turn the observer viewshed into the canonical binary result and
report visible-area statistics.

Primary path: ingest data/processed/viewshed_qgis.tif produced by the QGIS-native
qgis_process step (grass:r.viewshed or gdal:viewshed), reproject onto the full
analysis grid and binarise (visible = 1).

Fallback path (only if that raster is absent, i.e. no QGIS/viewshed algorithm):
a deterministic DEM-based binned-horizon line-of-sight in numpy — same inputs,
same definition, fully reproducible. The method used is recorded in metrics.json.

Reported: visible area (km²), % of the AOI, and % of the terrain within sensor
range. These are deterministic given the DEM, observer, heights and radius.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import (  # noqa: E402
    step_header, log, require, read_raster, write_raster, warp_to_grid,
    grid_profile, to_utm, xy_to_rowcol, sweep_viewshed)


def within_radius_mask(shape, transform, obs_xy, radius_m):
    """Boolean mask of cells whose centre is within radius_m of the observer."""
    h, w = shape
    rows, cols = np.mgrid[0:h, 0:w]
    xs = transform.c + (cols + 0.5) * transform.a
    ys = transform.f + (rows + 0.5) * transform.e
    return (xs - obs_xy[0]) ** 2 + (ys - obs_xy[1]) ** 2 <= radius_m ** 2


def ingest_qgis(dem_shape):
    """Warp the QGIS viewshed onto the analysis grid -> boolean visible mask."""
    tmp = os.path.join(C.PROC, "_viewshed_on_grid.tif")
    warp_to_grid(C.VIEWSHED_QGIS, C.DEM, tmp)   # nearest resampling
    v, _ = read_raster(tmp)
    os.remove(tmp)
    # gdal:viewshed = 255 visible / 0 not; grass:r.viewshed = 1 visible / 0 / null
    visible = np.isfinite(v) & (v >= 1)
    return visible


def main() -> int:
    step_header("02 — observer viewshed + visible-area statistics")
    require(os.path.exists(C.DEM), "run scripts/01_fetch_data.py first")
    dem, prof = read_raster(C.DEM)
    transform = prof["transform"]
    cell_area_km2 = abs(transform.a * transform.e) / 1e6

    obs_xy = C.observer_xy()
    orow, ocol = xy_to_rowcol(transform, *obs_xy)
    require(0 <= orow < dem.shape[0] and 0 <= ocol < dem.shape[1],
            "observer falls outside the DEM AOI")
    obs_ground = float(dem[int(orow), int(ocol)])

    provider_file = os.path.join(C.RESULTS, "viewshed_provider.txt")
    if os.path.exists(C.VIEWSHED_QGIS):
        provider = "qgis_process"
        if os.path.exists(provider_file):
            provider += " (" + open(provider_file).read().strip() + ")"
        log(f"ingesting QGIS viewshed: {provider}")
        visible = ingest_qgis(dem.shape)
    else:
        provider = "numpy DEM binned-horizon LOS (fallback — no QGIS viewshed)"
        log(provider)
        vis = sweep_viewshed(
            dem, (orow, ocol), C.OBSERVER_HEIGHT_M, C.TARGET_HEIGHT_M,
            max_radius_px=C.MAX_RADIUS_M / C.TARGET_RES, res_m=C.TARGET_RES,
            earth_r=C.EARTH_RADIUS_M, k=C.REFRACTION_K)
        visible = vis.astype(bool)

    # constrain to finite terrain within the sensor radius
    finite = np.isfinite(dem)
    in_range = within_radius_mask(dem.shape, transform, obs_xy, C.MAX_RADIUS_M)
    visible = visible & finite & in_range

    out = np.where(finite, visible.astype("uint8"), 255)
    write_raster(C.VIEWSHED, out, prof, dtype="uint8", nodata=255)

    n_visible = int(visible.sum())
    n_range = int((in_range & finite).sum())
    n_aoi = int(finite.sum())
    visible_km2 = n_visible * cell_area_km2
    range_km2 = n_range * cell_area_km2
    aoi_km2 = n_aoi * cell_area_km2

    stats = {
        "study_area": C.STUDY_AREA,
        "crs": C.TARGET_CRS,
        "resolution_m": C.TARGET_RES,
        "viewshed_provider": provider,
        "observer": C.OBSERVER,
        "observer_ground_elev_m": round(obs_ground, 1),
        "observer_height_m": C.OBSERVER_HEIGHT_M,
        "observer_eye_elev_m": round(obs_ground + C.OBSERVER_HEIGHT_M, 1),
        "target_height_m": C.TARGET_HEIGHT_M,
        "max_radius_km": C.MAX_RADIUS_M / 1000.0,
        "visible_area_km2": round(visible_km2, 2),
        "aoi_area_km2": round(aoi_km2, 2),
        "sensor_range_area_km2": round(range_km2, 2),
        "pct_of_aoi_visible": round(100.0 * n_visible / n_aoi, 2) if n_aoi else 0,
        "pct_of_range_visible": round(100.0 * n_visible / n_range, 2) if n_range else 0,
        "earth_curvature_k": C.REFRACTION_K,
    }
    metrics = {}
    if os.path.exists(C.METRICS_JSON):
        metrics = json.load(open(C.METRICS_JSON))
    metrics["viewshed"] = stats
    json.dump(metrics, open(C.METRICS_JSON, "w"), indent=2)

    log(f"observer eye elevation : {stats['observer_eye_elev_m']} m "
        f"(ground {stats['observer_ground_elev_m']} m + {C.OBSERVER_HEIGHT_M} m mast)")
    log(f"VISIBLE AREA           : {stats['visible_area_km2']} km²  "
        f"({stats['pct_of_aoi_visible']}% of AOI, "
        f"{stats['pct_of_range_visible']}% of the {C.MAX_RADIUS_M/1000:.0f} km disc)")
    log(f"viewshed raster        : {C.VIEWSHED}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
