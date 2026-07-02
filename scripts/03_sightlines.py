#!/usr/bin/env python3
"""
03_sightlines.py — line-of-sight (intervisibility) from the observer to each
configured target over the DEM terrain.

For every target we march the sightline across the terrain (curvature+refraction
corrected) and decide visible / obstructed by the standard maximum-elevation-angle
test. Results are written as an EPSG:4326 GeoJSON of coloured sightlines plus an
observer point, and summarised into metrics.json. Fully deterministic.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import (  # noqa: E402
    step_header, log, require, read_raster, to_utm, line_of_sight)


def _feature(coords_lonlat, props):
    return {"type": "Feature",
            "geometry": {"type": "LineString", "coordinates": coords_lonlat},
            "properties": props}


def main() -> int:
    step_header("03 — line-of-sight to targets")
    require(os.path.exists(C.DEM), "run scripts/01_fetch_data.py first")
    dem, prof = read_raster(C.DEM)
    transform = prof["transform"]

    obs_xy = C.observer_xy()
    features = []
    results = []
    for t in C.TARGETS:
        tgt_xy = to_utm(t["lon"], t["lat"], C.SOURCE_CRS, C.TARGET_CRS)
        los = line_of_sight(
            dem, transform, obs_xy, tgt_xy,
            C.OBSERVER_HEIGHT_M, t["height"], C.TARGET_RES,
            earth_r=C.EARTH_RADIUS_M, k=C.REFRACTION_K)
        rec = {
            "name": t["name"],
            "visible": los["visible"],
            "distance_km": round(los["distance_m"] / 1000.0, 2),
            "target_ground_m": round(los["tgt_ground"], 1) if los["tgt_ground"] else None,
            "target_height_m": t["height"],
        }
        results.append(rec)
        features.append(_feature(
            [[C.OBSERVER["lon"], C.OBSERVER["lat"]], [t["lon"], t["lat"]]],
            {**rec, "status": "clear" if los["visible"] else "obstructed"}))
        log(f"{t['name']:<16} {los['distance_m']/1000:5.1f} km  "
            f"{'VISIBLE ' if los['visible'] else 'OBSTRUCTED'}")

    fc = {"type": "FeatureCollection", "features": features}
    json.dump(fc, open(C.SIGHTLINES_GEOJSON, "w"))
    json.dump({"type": "FeatureCollection", "features": [{
        "type": "Feature",
        "geometry": {"type": "Point",
                     "coordinates": [C.OBSERVER["lon"], C.OBSERVER["lat"]]},
        "properties": {"name": C.OBSERVER["name"],
                       "height_m": C.OBSERVER_HEIGHT_M}}]},
        open(C.OBSERVER_GEOJSON, "w"))

    n_vis = sum(r["visible"] for r in results)
    metrics = json.load(open(C.METRICS_JSON)) if os.path.exists(C.METRICS_JSON) else {}
    metrics["sightlines"] = {
        "n_targets": len(results),
        "n_visible": n_vis,
        "n_obstructed": len(results) - n_vis,
        "targets": results,
    }
    json.dump(metrics, open(C.METRICS_JSON, "w"), indent=2)
    log(f"{n_vis}/{len(results)} targets visible; sightlines -> {C.SIGHTLINES_GEOJSON}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
