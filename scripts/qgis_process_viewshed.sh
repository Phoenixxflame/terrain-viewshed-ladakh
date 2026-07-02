#!/usr/bin/env bash
# qgis_process_viewshed.sh — the CORE, QGIS-NATIVE step of this project.
#
# Compute the observer viewshed over the UTM DEM through the QGIS CLI:
#   grass:r.viewshed  (preferred)  OR  gdal:viewshed  (QGIS-native fallback)
#   -> data/processed/viewshed_qgis.tif
#
# The viewshed is genuinely a QGIS-native algorithm; this is where QGIS does the
# load-bearing work. scripts/02_viewshed.py ingests this raster and only falls
# back to a numpy DEM line-of-sight if qgis_process (or any viewshed algorithm)
# is unavailable.
#
# Preference order: GRASS r.viewshed is the algorithm CLAUDE.md names, but many
# QGIS installs load 0 GRASS algorithms (no GRASS binary wired in). In that case
# we use GDAL's gdal:viewshed, which is also a QGIS-native algorithm exposed
# through qgis_process. Observer coordinates are taken from config.py (pyproj) so
# the CLI and the Python steps agree exactly.
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=/dev/null
source "$HERE/qgis_env.sh"

if [ "$QGIS_OK" != "1" ]; then
  echo "qgis_process not found — skipping QGIS viewshed (02 uses numpy fallback)."
  exit 0
fi

DEM="$HERE/data/processed/dem_utm.tif"
OUT="$HERE/data/processed/viewshed_qgis.tif"
if [ ! -f "$DEM" ]; then
  echo "DEM not found ($DEM) — run scripts/01_fetch_data.py first." >&2
  exit 1
fi

# Pull observer + sensor parameters from config.py using the (already active) venv
# Python, so there is a single source of truth.
PY="${PYTHON:-python}"
read -r OBS_XY OBS_H TGT_H RADIUS <<EOF
$($PY - <<'PYEOF'
import config as C
x, y = C.observer_xy()
print(f"{x:.3f},{y:.3f}", C.OBSERVER_HEIGHT_M, C.TARGET_HEIGHT_M, C.MAX_RADIUS_M)
PYEOF
)
EOF

echo "Observer XY (EPSG:32643): $OBS_XY  obs_h=$OBS_H  tgt_h=$TGT_H  radius=$RADIUS m"

# Does this install actually load grass:r.viewshed?
if "$QGIS_PROCESS" list 2>/dev/null | grep -q "grass:r.viewshed"; then
  echo "Running grass:r.viewshed ..."
  OBS_X="${OBS_XY%,*}"; OBS_Y="${OBS_XY#*,}"
  "$QGIS_PROCESS" run grass:r.viewshed -- \
    input="$DEM" \
    coordinates="$OBS_X,$OBS_Y" \
    observer_elevation="$OBS_H" \
    target_elevation="$TGT_H" \
    max_distance="$RADIUS" \
    "-b=true" \
    output="$OUT"
  echo "grass:r.viewshed" > "$HERE/results/viewshed_provider.txt"
else
  echo "No GRASS algorithms load here — running QGIS-native gdal:viewshed ..."
  "$QGIS_PROCESS" run gdal:viewshed -- \
    INPUT="$DEM" BAND=1 \
    OBSERVER="$OBS_XY" \
    OBSERVER_HEIGHT="$OBS_H" \
    TARGET_HEIGHT="$TGT_H" \
    MAX_DISTANCE="$RADIUS" \
    OUTPUT="$OUT"
  echo "gdal:viewshed" > "$HERE/results/viewshed_provider.txt"
fi

echo "viewshed written -> $OUT"

# Cartography: a hillshade for the viewshed map and project.qgz, also via the
# QGIS CLI (gdal:hillshade). Non-fatal — figures fall back to a numpy hillshade.
HS="$HERE/data/processed/hillshade.tif"
echo "Running gdal:hillshade ..."
"$QGIS_PROCESS" run gdal:hillshade -- \
  INPUT="$DEM" BAND=1 Z_FACTOR=1.0 AZIMUTH=315 ALTITUDE=45 \
  COMBINED=false COMPUTE_EDGES=true OUTPUT="$HS" \
  && echo "hillshade written -> $HS" || echo "hillshade step failed (non-fatal)."
