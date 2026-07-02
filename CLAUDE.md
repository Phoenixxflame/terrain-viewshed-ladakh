# CLAUDE.md — 05 Terrain Viewshed / Flight-Corridor Analysis

Inherits all rules from the umbrella `../CLAUDE.md`. This file holds the specifics.

## Goal
Terrain **visibility and line-of-sight analysis** over a Himalayan/border region:
viewshed from observer point(s), radar/sensor line-of-sight, and terrain-clearance
along a low-level flight corridor. A defense/aviation-domain geospatial task (and a
deliberate brand signal toward an aviation career path).

## Verifiable result (the centrepiece)
Viewshed and line-of-sight are **deterministic**: given a DEM, observer location,
observer/target heights and radius, the visible/not-visible result is exactly
reproducible and checkable against the algorithm's definition. Report: visible area
(km² and % of AOI), and a **terrain-clearance profile** along the corridor with the
minimum clearance and any terrain-violation segments flagged. Lead the README with
"X km² visible / minimum clearance Y m over the N-km corridor".

## Study area & data (open)
- **DEM:** SRTM/Copernicus 30 m (OpenTopography) for the AOI.
- **Inputs you define in `config.py`:** observer point(s) (lat/lon + height),
  target/sensor parameters, max radius, and a corridor polyline (waypoints) with a
  flight altitude (AGL or MSL) for the clearance profile.

## Method (phases — commit after each)
0. Env check.
1. **Prep DEM** (reproject to metric CRS).
2. **Viewshed** from the observer point(s) via `qgis_process` (GRASS
   `r.viewshed` or the QGIS visibility tools) → binary visible raster + stats.
3. **Line-of-sight** along sightlines to targets; flag obstructed sightlines.
4. **Corridor clearance:** sample the DEM along the corridor polyline, compute
   clearance = flight altitude − terrain, output a profile (CSV + figure) and flag
   segments below a safety margin.
5. **Visualise:** viewshed map, clearance-profile plot, styled `project.qgz`
   (PyQGIS), interactive Leaflet map showing visible area + corridor.
6. README + smoke tests + `run_all.sh`.

## QGIS-visible requirement
The viewshed itself should run through `qgis_process` (GRASS/SAGA provider) — this
is a genuinely QGIS-native algorithm, so this project leans on QGIS more than the
others. Build the styled `project.qgz` via PyQGIS.

## Base repos / search terms
"QGIS viewshed r.viewshed python", "line of sight terrain analysis GDAL github",
"terrain profile along line QGIS". Keep + credit any forked LICENSE.

## Definition of done
Visible-area stats + clearance profile reported and reproducible; viewshed +
profile figures; `project.qgz`; interactive map; tests pass. Note: verifiability
here is determinism/reproducibility, not accuracy-vs-truth — state that in the README.
