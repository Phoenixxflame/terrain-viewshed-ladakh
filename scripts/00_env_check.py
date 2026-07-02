#!/usr/bin/env python3
"""
00_env_check.py — verify the Python geospatial stack is importable and report
whether the QGIS CLI (qgis_process) and a working viewshed algorithm are
available.

Exits non-zero with an exact install command if a REQUIRED library is missing,
so run_all.sh halts early instead of failing deep in the pipeline.

Viewshed provider note: the genuinely QGIS-native step here is the viewshed run
through qgis_process. GRASS r.viewshed is preferred, but many installs load 0
GRASS algorithms (no GRASS binary wired in); GDAL's gdal:viewshed is a fully
QGIS-native alternative and is what we use. If neither is present the pipeline
falls back to a documented DEM-based binned-horizon line-of-sight in numpy.
"""
import importlib
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pipeline_utils import step_header, log  # noqa: E402

REQUIRED = [
    "numpy", "scipy", "pandas", "rasterio", "geopandas", "shapely", "pyproj",
    "matplotlib", "folium",
]


def find_qgis_process():
    qp = shutil.which("qgis_process")
    if qp:
        return qp
    import glob
    for app in sorted(glob.glob("/Applications/QGIS*.app")):
        cand = os.path.join(app, "Contents", "MacOS", "qgis_process")
        if os.path.exists(cand):
            return cand
    return None


def main() -> int:
    step_header("00 — environment check")
    missing = []
    for mod in REQUIRED:
        try:
            m = importlib.import_module(mod)
            log(f"OK   {mod:<12} {getattr(m, '__version__', '?')}")
        except Exception as exc:  # noqa: BLE001
            missing.append(mod)
            log(f"MISS {mod:<12} ({exc})")

    if missing:
        print("\nERROR: missing required libraries. Install with:\n", flush=True)
        print(f"    pip install {' '.join(missing)}\n", flush=True)
        return 1

    step_header("QGIS CLI + viewshed provider")
    qp = find_qgis_process()
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    if not qp:
        log("qgis_process NOT found — viewshed will use the numpy DEM-LOS "
            "fallback and project.qgz will be skipped. Install QGIS or set "
            "QGIS_APP to enable the QGIS-native step.")
        log("environment OK")
        return 0

    try:
        out = subprocess.run([qp, "--version"], capture_output=True, text=True,
                             timeout=90, env=env)
        ver = next((l for l in out.stdout.splitlines() if "QGIS" in l), "found")
        log(f"OK   {ver.strip()}  ({qp})")
    except Exception as exc:  # noqa: BLE001
        log(f"FOUND {qp} (version probe failed: {exc})")

    try:
        algos = subprocess.run([qp, "list"], capture_output=True, text=True,
                               timeout=180, env=env).stdout
        has_grass = "grass:r.viewshed" in algos
        has_gdal = "gdal:viewshed" in algos
        n_grass = algos.count("grass:")
        log(f"grass:r.viewshed : {'yes' if has_grass else 'no'} "
            f"({n_grass} GRASS algos loaded)")
        log(f"gdal:viewshed    : {'yes' if has_gdal else 'no'}")
        if has_grass:
            log("→ viewshed will run through grass:r.viewshed (preferred).")
        elif has_gdal:
            log("→ no GRASS algos load here; viewshed runs through the "
                "QGIS-native gdal:viewshed (see README).")
        else:
            log("→ no QGIS viewshed algorithm; using numpy DEM-LOS fallback.")
    except Exception as exc:  # noqa: BLE001
        log(f"could not list algorithms: {exc}")

    log("environment OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
