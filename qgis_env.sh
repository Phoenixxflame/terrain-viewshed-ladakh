#!/usr/bin/env bash
# qgis_env.sh — locate a headless QGIS install and export the environment for
# BOTH entry points, kept separate because they need different things:
#
#   * qgis_process (the CLI)  — needs only PROJ/GDAL data + offscreen Qt. It must
#     NOT inherit a custom PYTHONHOME/PYTHONPATH or it fails to load its bundled
#     Python support library.
#   * PyQGIS via the bundled python — needs PYTHONHOME + PYTHONPATH set.
#
# After `source qgis_env.sh`:
#   QGIS_OK=1 on success.
#   "$QGIS_PROCESS" ...                          # run the CLI directly
#   run_pyqgis script.py                         # run a PyQGIS script correctly
# Exported: QGIS_PROCESS, QGIS_PYTHON, QGIS_PYTHONHOME, QGIS_PYTHONPATH,
#           PROJ_LIB, PROJ_DATA, GDAL_DATA, QT_QPA_PLATFORM.

QGIS_OK=0
QGIS_PROCESS=""
QGIS_PYTHON=""
QGIS_PYTHONHOME=""
QGIS_PYTHONPATH=""

_candidates=(
  "${QGIS_APP:-}"
  /Applications/QGIS*.app
  /Applications/QGIS-LTR.app
)
_app=""
for c in "${_candidates[@]}"; do
  [ -z "$c" ] && continue
  for app in $c; do
    if [ -x "$app/Contents/MacOS/qgis_process" ]; then
      _app="$app"; break 2
    fi
  done
done

if [ -n "$_app" ]; then
  # macOS .app bundle
  QGIS_PROCESS="$_app/Contents/MacOS/qgis_process"
  QGIS_PYTHON="$(ls "$_app"/Contents/MacOS/python3.* 2>/dev/null | head -1)"
  QGIS_PYTHONHOME="$_app/Contents/Frameworks"
  QGIS_PYTHONPATH="$(ls -d "$_app"/Contents/Resources/python*/site-packages 2>/dev/null | head -1)"
  _proj="$(dirname "$(find "$_app" -name proj.db 2>/dev/null | head -1)")"
  export PROJ_LIB="$_proj"
  export PROJ_DATA="$_proj"
  _gdal="$_app/Contents/Resources/qgis/gdal"
  [ -d "$_gdal" ] && export GDAL_DATA="$_gdal"
  export QT_QPA_PLATFORM=offscreen
  QGIS_OK=1
elif command -v qgis_process >/dev/null 2>&1; then
  # Linux / PATH install — CLI and PyQGIS share one Python here
  QGIS_PROCESS="$(command -v qgis_process)"
  QGIS_PYTHON="$(command -v python3)"
  export QT_QPA_PLATFORM=offscreen
  QGIS_OK=1
fi

# Run a PyQGIS script with the bundled Python and the right PYTHON* env, without
# polluting the CLI's environment.
run_pyqgis() {
  if [ "$QGIS_OK" != "1" ]; then
    echo "QGIS not available — cannot run PyQGIS." >&2
    return 1
  fi
  if [ -n "$QGIS_PYTHONHOME" ]; then
    PYTHONHOME="$QGIS_PYTHONHOME" PYTHONPATH="$QGIS_PYTHONPATH" \
      QGIS_PREFIX_PATH="$(dirname "$QGIS_PROCESS")" \
      "$QGIS_PYTHON" "$@"
  else
    "$QGIS_PYTHON" "$@"
  fi
}

export QGIS_OK QGIS_PROCESS QGIS_PYTHON QGIS_PYTHONHOME QGIS_PYTHONPATH
