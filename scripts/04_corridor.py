#!/usr/bin/env python3
"""
04_corridor.py — terrain-clearance profile along the low-level flight corridor.

Samples the DEM every CORRIDOR_STEP_M along the corridor polyline, computes
clearance = flight_altitude_MSL − terrain, and flags any run of samples whose
clearance drops below the safety margin as a terrain-violation segment.

Outputs (all deterministic):
  results/corridor_profile.csv        per-sample dist/terrain/clearance/violation
  results/corridor.geojson            the corridor centreline (EPSG:4326)
  results/corridor_violations.geojson violation sub-segments (EPSG:4326)
  metrics.json['corridor']            min clearance (+ location), violation stats
"""
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import (  # noqa: E402
    step_header, log, require, read_raster, to_utm, sample_along_line)


def _runs(mask: np.ndarray):
    """Yield (start_idx, end_idx_inclusive) of contiguous True runs."""
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return
    splits = np.where(np.diff(idx) > 1)[0]
    starts = np.concatenate([[idx[0]], idx[splits + 1]])
    ends = np.concatenate([idx[splits], [idx[-1]]])
    for s, e in zip(starts, ends):
        yield int(s), int(e)


def main() -> int:
    step_header("04 — flight-corridor terrain clearance")
    require(os.path.exists(C.DEM), "run scripts/01_fetch_data.py first")
    dem, prof = read_raster(C.DEM)
    transform = prof["transform"]

    pts_xy = [to_utm(lon, lat, C.SOURCE_CRS, C.TARGET_CRS) for lon, lat in C.CORRIDOR]
    d, xs, ys, terrain = sample_along_line(dem, transform, pts_xy, C.CORRIDOR_STEP_M)
    require(np.isfinite(terrain).all(), "corridor leaves the DEM AOI")

    alt = C.FLIGHT_ALT_MSL_M
    clearance = alt - terrain
    violation = clearance < C.SAFETY_MARGIN_M

    # back to lon/lat for outputs
    lon, lat = to_utm(xs, ys, C.TARGET_CRS, C.SOURCE_CRS)

    df = pd.DataFrame({
        "dist_km": np.round(d / 1000.0, 4),
        "lon": np.round(lon, 6), "lat": np.round(lat, 6),
        "terrain_m": np.round(terrain, 1),
        "flight_alt_msl_m": alt,
        "clearance_m": np.round(clearance, 1),
        "below_margin": violation.astype(int),
    })
    df.to_csv(C.CORRIDOR_CSV, index=False)

    # corridor centreline geojson
    line = {"type": "Feature",
            "geometry": {"type": "LineString",
                         "coordinates": [[float(a), float(b)] for a, b in zip(lon, lat)]},
            "properties": {"flight_alt_msl_m": alt,
                           "length_km": round(d[-1] / 1000.0, 2)}}
    json.dump({"type": "FeatureCollection", "features": [line]},
              open(C.CORRIDOR_GEOJSON, "w"))

    # violation sub-segments
    vio_feats = []
    seg_step = d[1] - d[0] if len(d) > 1 else 0.0
    total_vio_len = 0.0
    for s, e in _runs(violation):
        seg_len = (d[e] - d[s]) + seg_step
        total_vio_len += seg_len
        vio_feats.append({
            "type": "Feature",
            "geometry": {"type": "LineString",
                         "coordinates": [[float(lon[i]), float(lat[i])]
                                         for i in range(s, e + 1)]},
            "properties": {
                "start_km": round(d[s] / 1000.0, 2),
                "end_km": round(d[e] / 1000.0, 2),
                "length_km": round(seg_len / 1000.0, 2),
                "min_clearance_m": round(float(clearance[s:e + 1].min()), 1),
            }})
    json.dump({"type": "FeatureCollection", "features": vio_feats},
              open(C.VIOLATIONS_GEOJSON, "w"))

    imin = int(np.argmin(clearance))
    corridor_stats = {
        "length_km": round(d[-1] / 1000.0, 2),
        "flight_alt_msl_m": alt,
        "safety_margin_m": C.SAFETY_MARGIN_M,
        "step_m": C.CORRIDOR_STEP_M,
        "n_samples": int(d.size),
        "terrain_min_m": round(float(np.nanmin(terrain)), 1),
        "terrain_max_m": round(float(np.nanmax(terrain)), 1),
        "min_clearance_m": round(float(clearance[imin]), 1),
        "min_clearance_at_km": round(float(d[imin] / 1000.0), 2),
        "max_clearance_m": round(float(np.nanmax(clearance)), 1),
        "n_violation_segments": len(vio_feats),
        "violation_length_km": round(total_vio_len / 1000.0, 2),
        "pct_below_margin": round(100.0 * float(violation.mean()), 1),
        "terrain_violation": bool((clearance < 0).any()),
    }
    metrics = json.load(open(C.METRICS_JSON)) if os.path.exists(C.METRICS_JSON) else {}
    metrics["corridor"] = corridor_stats
    json.dump(metrics, open(C.METRICS_JSON, "w"), indent=2)

    log(f"corridor length        : {corridor_stats['length_km']} km "
        f"(flight alt {alt:.0f} m MSL, margin {C.SAFETY_MARGIN_M:.0f} m)")
    log(f"MIN CLEARANCE          : {corridor_stats['min_clearance_m']} m "
        f"at {corridor_stats['min_clearance_at_km']} km"
        + ("  ⚠ TERRAIN VIOLATION" if corridor_stats["terrain_violation"] else ""))
    log(f"violation segments     : {corridor_stats['n_violation_segments']} "
        f"({corridor_stats['violation_length_km']} km, "
        f"{corridor_stats['pct_below_margin']}% of route below margin)")
    log(f"profile CSV            : {C.CORRIDOR_CSV}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
