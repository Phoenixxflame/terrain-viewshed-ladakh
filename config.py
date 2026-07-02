"""
config.py — central parameters for the terrain viewshed / flight-corridor
analysis over the Leh–Ladakh reach of the upper Indus valley (a Himalayan
border region, and a deliberately aviation-relevant setting: Leh has one of the
world's highest airfields with terrain-constrained approaches).

Everything a reviewer might tune (study area, CRS, observer, sensor targets,
flight corridor, safety margins, data sources) lives here so the numbered
scripts stay declarative. All paths are absolute, derived from this file's
location, so scripts work no matter what directory they are launched from.

Verifiability here is DETERMINISM / REPRODUCIBILITY, not accuracy-vs-truth:
given this DEM, observer, heights and radius, the viewshed and every line of
sight are exactly reproducible and checkable against the algorithm definition.
"""
from __future__ import annotations

import os

# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
ROOT = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(ROOT, "data", "raw")
PROC = os.path.join(ROOT, "data", "processed")
RESULTS = os.path.join(ROOT, "results")
FIGURES = os.path.join(ROOT, "figures")
WEB = os.path.join(ROOT, "web")

for _d in (RAW, PROC, RESULTS, FIGURES, WEB):
    os.makedirs(_d, exist_ok=True)

# --------------------------------------------------------------------------- #
# Study area — Leh–Ladakh reach of the upper Indus valley (EPSG:4326).
# ~1.0° x 0.8° → ~92 km x 89 km of high Himalaya: valley floor ~3.2 km,
# ridge crests to ~6 km. Strong relief makes the viewshed and terrain-clearance
# results meaningful.
# --------------------------------------------------------------------------- #
AOI = {"west": 77.00, "south": 33.90, "east": 78.00, "north": 34.70}
STUDY_AREA = "Leh–Ladakh reach, upper Indus valley, Ladakh, India"

# --------------------------------------------------------------------------- #
# CRS / analysis grid
# --------------------------------------------------------------------------- #
SOURCE_CRS = "EPSG:4326"
TARGET_CRS = "EPSG:32643"   # UTM zone 43N — projected, metres (77°E ∈ 72–78°E)
TARGET_RES = 30.0           # metres (SRTM 30 m analysis grid)

# --------------------------------------------------------------------------- #
# Open-data source — AWS Terrain Tiles "Skadi" SRTM 30 m (public, no key).
# Two 1°x1° tiles cover the AOI (lat 33–34 and 34–35, lon 77–78).
# CLAUDE.md names OpenTopography SRTM/Copernicus 30 m; Skadi serves the identical
# SRTMGL1 voids-filled product key-free, so we use it for reproducibility.
# --------------------------------------------------------------------------- #
SKADI_TILES = ["N33E077", "N34E077"]
SKADI_URL = "https://s3.amazonaws.com/elevation-tiles-prod/skadi/{row}/{tile}.hgt.gz"

# --------------------------------------------------------------------------- #
# Rasters
# --------------------------------------------------------------------------- #
DEM_RAW = os.path.join(RAW, "dem.tif")            # SRTM 30 m, clipped (EPSG:4326)
DEM = os.path.join(PROC, "dem_utm.tif")           # canonical analysis grid (m, UTM)
HILLSHADE = os.path.join(PROC, "hillshade.tif")   # gdal:hillshade (for cartography)
VIEWSHED_QGIS = os.path.join(PROC, "viewshed_qgis.tif")  # raw gdal:viewshed output
VIEWSHED = os.path.join(RESULTS, "viewshed.tif")  # canonical binary viewshed (0/1)

# --------------------------------------------------------------------------- #
# Observer (radar / observation post)
# --------------------------------------------------------------------------- #
# A ridge-top observation post commanding the Leh basin. Height is the sensor
# mast above ground; target height is how far above ground a target must rise to
# be seen (aircraft/vehicle silhouette). Max radius bounds the sensor range.
OBSERVER = {"lon": 77.5579, "lat": 34.2774, "name": "Summit OP (Leh basin, ~5.6 km)"}
OBSERVER_HEIGHT_M = 15.0     # sensor mast above ground
TARGET_HEIGHT_M = 2.0        # target silhouette above ground (ground targets)
MAX_RADIUS_M = 25000.0       # sensor max range (metres)

# --------------------------------------------------------------------------- #
# Line-of-sight targets (sensor / intervisibility checks from the observer)
# --------------------------------------------------------------------------- #
# name, lon, lat, height-above-ground (m). Mix of near/far and in-/out-of-valley
# so some sightlines are clear and some are terrain-obstructed.
TARGETS = [
    {"name": "Leh airfield",   "lon": 77.5460, "lat": 34.1360, "height": 0.0},
    {"name": "Khardung ridge", "lon": 77.6050, "lat": 34.2780, "height": 0.0},
    {"name": "Choglamsar",     "lon": 77.5900, "lat": 34.0900, "height": 0.0},
    {"name": "Saboo valley",   "lon": 77.6300, "lat": 34.1400, "height": 0.0},
    {"name": "Nimmu bend",     "lon": 77.3400, "lat": 34.2100, "height": 0.0},
]

# --------------------------------------------------------------------------- #
# Flight corridor (low-level route) — waypoints (lon, lat) and flight altitude.
# Clearance = flight_altitude_MSL − terrain along the route. Segments whose
# clearance drops below SAFETY_MARGIN_M are flagged as terrain violations.
# --------------------------------------------------------------------------- #
CORRIDOR = [
    (77.3400, 34.2100),   # Nimmu bend (down-valley entry)
    (77.4600, 34.1700),
    (77.5500, 34.1400),   # over the Leh basin
    (77.6600, 34.0800),
    (77.7600, 34.0300),
    (77.8200, 33.9800),   # Upshi junction (up-valley exit)
]
FLIGHT_ALT_MSL_M = 4400.0    # planned barometric altitude, metres above sea level
SAFETY_MARGIN_M = 300.0      # minimum acceptable terrain clearance
CORRIDOR_STEP_M = 90.0       # DEM sampling interval along the corridor (m)

# Earth-curvature correction for line-of-sight (drop of the earth over distance).
# gdal:viewshed applies its own curvature coefficient; our DEM-based LOS uses the
# standard refracted-earth model: drop = (1 − k) · d² / (2 R). Set to 0 to
# disable. k≈0.13 std atmosphere → effective 7/6 earth radius.
EARTH_RADIUS_M = 6371000.0
REFRACTION_K = 0.13

# --------------------------------------------------------------------------- #
# Tabular / metric outputs
# --------------------------------------------------------------------------- #
SIGHTLINES_GEOJSON = os.path.join(RESULTS, "sightlines.geojson")
CORRIDOR_CSV = os.path.join(RESULTS, "corridor_profile.csv")
CORRIDOR_GEOJSON = os.path.join(RESULTS, "corridor.geojson")
VIOLATIONS_GEOJSON = os.path.join(RESULTS, "corridor_violations.geojson")
OBSERVER_GEOJSON = os.path.join(RESULTS, "observer.geojson")
METRICS_JSON = os.path.join(RESULTS, "metrics.json")

# --------------------------------------------------------------------------- #
# Cartography
# --------------------------------------------------------------------------- #
VISIBLE_COLOR = "#1a9850"     # visible terrain
HIDDEN_COLOR = "#d73027"      # hidden terrain
OBSERVER_COLOR = "#000000"
CORRIDOR_COLOR = "#2166ac"
VIOLATION_COLOR = "#d73027"
CLEAR_LOS_COLOR = "#1a9850"
BLOCKED_LOS_COLOR = "#d73027"


# --------------------------------------------------------------------------- #
# Derived: observer / targets in the analysis CRS (metres). Computed with pyproj
# so the qgis_process viewshed shell step and the Python steps agree exactly.
# --------------------------------------------------------------------------- #
def _to_utm(lon: float, lat: float):
    from pyproj import Transformer
    tr = Transformer.from_crs(SOURCE_CRS, TARGET_CRS, always_xy=True)
    return tr.transform(lon, lat)


def observer_xy():
    """Observer easting, northing in TARGET_CRS (metres)."""
    return _to_utm(OBSERVER["lon"], OBSERVER["lat"])


def observer_xy_str() -> str:
    """'x,y' string for gdal:viewshed OBSERVER."""
    x, y = observer_xy()
    return f"{x:.3f},{y:.3f}"
