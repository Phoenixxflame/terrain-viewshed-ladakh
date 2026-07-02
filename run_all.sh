#!/usr/bin/env bash
# run_all.sh — reproduce every output from open data on a clean clone.
#
# Python steps run on the project venv (rasterio/pandas/matplotlib/folium).
# The load-bearing viewshed and the hillshade go through the QGIS CLI
# (qgis_process: gdal:viewshed / grass:r.viewshed + gdal:hillshade), and one
# step builds the styled project.qgz with QGIS's own Python. If no QGIS install
# is found the viewshed degrades gracefully to a documented numpy DEM
# line-of-sight fallback and project.qgz is skipped.
#
# Verifiability here is DETERMINISM / REPRODUCIBILITY: identical inputs (DEM,
# observer, heights, radius, corridor) → identical viewshed, sightlines and
# clearance profile. The smoke tests re-derive and assert this.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"

# --- activate the shared venv if present ---------------------------------- #
if [ -z "${VIRTUAL_ENV:-}" ]; then
  for v in "$HERE/.venv" "$HERE/../.venv" "$HERE/venv"; do
    if [ -f "$v/bin/activate" ]; then
      # shellcheck source=/dev/null
      source "$v/bin/activate"; break
    fi
  done
fi
PY="${PYTHON:-python}"
echo "Using Python: $($PY -c 'import sys; print(sys.executable)')"

# --- env check + data ----------------------------------------------------- #
$PY scripts/00_env_check.py
$PY scripts/01_fetch_data.py

# --- QGIS CORE step: observer viewshed + hillshade via qgis_process -------- #
echo ""
echo "=== QGIS core step (gdal:viewshed / grass:r.viewshed + gdal:hillshade) ==="
(
  # shellcheck source=/dev/null
  source "$HERE/qgis_env.sh"
  if [ "$QGIS_OK" = "1" ]; then
    bash "$HERE/scripts/qgis_process_viewshed.sh"
  else
    echo "QGIS not found — viewshed will use the numpy DEM-LOS fallback (step 02)."
  fi
) || echo "WARNING: QGIS viewshed step failed (non-fatal); step 02 falls back."

# --- viewshed stats, line-of-sight, corridor clearance -------------------- #
$PY scripts/02_viewshed.py
$PY scripts/03_sightlines.py
$PY scripts/04_corridor.py

# --- figures + web map ---------------------------------------------------- #
$PY scripts/05_figures.py
$PY scripts/06_web_map.py

# --- QGIS project build: styled project.qgz (separate Python, optional) --- #
echo ""
echo "=== QGIS project build (project.qgz) ==="
(
  # shellcheck source=/dev/null
  source "$HERE/qgis_env.sh"
  if [ "$QGIS_OK" = "1" ]; then
    run_pyqgis "$HERE/scripts/07_qgis_project.py"
  else
    echo "QGIS not found — skipped project.qgz. Install QGIS (or set QGIS_APP)"
    echo "and re-run scripts/07_qgis_project.py with QGIS's Python."
  fi
) || echo "WARNING: the QGIS project step failed (non-fatal); core outputs unaffected."

# --- smoke tests ---------------------------------------------------------- #
echo ""
echo "=== smoke tests ==="
$PY tests/test_smoke.py

echo ""
echo "=== DONE — headline metrics ==="
$PY - <<'PYEOF'
import json, os
import config as C
if os.path.exists(C.METRICS_JSON):
    m = json.load(open(C.METRICS_JSON))
    v, s, c = m["viewshed"], m["sightlines"], m["corridor"]
    print(f"  Study area          : {v['study_area']}")
    print(f"  Viewshed provider   : {v['viewshed_provider']}")
    print(f"  Observer eye elev   : {v['observer_eye_elev_m']} m")
    print(f"  VISIBLE AREA        : {v['visible_area_km2']} km²  "
          f"({v['pct_of_range_visible']}% of the {v['max_radius_km']:.0f} km disc, "
          f"{v['pct_of_aoi_visible']}% of AOI)")
    print(f"  Sightlines clear    : {s['n_visible']}/{s['n_targets']}")
    print(f"  Corridor            : {c['length_km']} km @ {c['flight_alt_msl_m']:.0f} m MSL")
    print(f"  MIN CLEARANCE       : {c['min_clearance_m']} m at {c['min_clearance_at_km']} km"
          + ("  (TERRAIN VIOLATION)" if c['terrain_violation'] else ""))
    print(f"  Violation segments  : {c['n_violation_segments']} "
          f"({c['violation_length_km']} km, {c['pct_below_margin']}% of route)")
PYEOF
