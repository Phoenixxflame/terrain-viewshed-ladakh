"""
pipeline_utils.py — shared raster/geometry helpers for the terrain viewshed /
flight-corridor pipeline. Dependency-light (rasterio + numpy + pyproj). Raster
IO and the Skadi download/warp helpers are adapted from project 04; the
line-of-sight, sweep-viewshed and profile-sampling helpers are new here.

All visibility maths is deterministic: identical inputs → identical output
arrays (verified by tests/test_smoke.py).
"""
from __future__ import annotations

import os
import sys
import time
import urllib.request

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import calculate_default_transform, reproject

NODATA = -9999.0


# --------------------------------------------------------------------------- #
# Logging
# --------------------------------------------------------------------------- #
def log(msg: str) -> None:
    print(f"  {msg}", flush=True)


def step_header(title: str) -> None:
    print(f"\n=== {title} ===", flush=True)


def require(condition: bool, message: str) -> None:
    """Hard precondition: print an actionable message and exit non-zero."""
    if not condition:
        print(f"\nERROR: {message}", file=sys.stderr, flush=True)
        sys.exit(1)


# --------------------------------------------------------------------------- #
# Raster IO
# --------------------------------------------------------------------------- #
def read_raster(path: str, band: int = 1):
    """Return (array_float32_with_nan, profile). Nodata becomes NaN."""
    with rasterio.open(path) as src:
        arr = src.read(band).astype("float32")
        prof = src.profile.copy()
        nod = src.nodata
    if nod is not None:
        arr = np.where(arr == nod, np.nan, arr)
    return arr, prof


def write_raster(path: str, arr: np.ndarray, profile: dict,
                 dtype: str = "float32", nodata: float = NODATA) -> str:
    """Write a single-band raster, replacing NaN with `nodata`."""
    out = np.array(arr, dtype=dtype)
    if np.issubdtype(out.dtype, np.floating):
        out = np.where(np.isnan(out), nodata, out)
    prof = profile.copy()
    prof.update(count=1, dtype=dtype, nodata=nodata, compress="deflate",
                tiled=True, driver="GTiff")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(out, 1)
    return path


def grid_profile(path: str) -> dict:
    """Profile of the canonical analysis grid (the processed DEM)."""
    with rasterio.open(path) as src:
        return src.profile.copy()


def warp_to_grid(src_path: str, grid_path: str, out_path: str,
                 resampling: Resampling = Resampling.nearest,
                 src_band: int = 1) -> str:
    """Reproject/resample a source raster onto the exact grid of `grid_path`."""
    with rasterio.open(grid_path) as grid:
        dst_profile = grid.profile.copy()
        dst_crs = grid.crs
        dst_transform = grid.transform
        dst_w, dst_h = grid.width, grid.height

    dst = np.full((dst_h, dst_w), np.nan, dtype="float32")
    with rasterio.open(src_path) as src:
        reproject(
            source=rasterio.band(src, src_band), destination=dst,
            src_transform=src.transform, src_crs=src.crs,
            dst_transform=dst_transform, dst_crs=dst_crs,
            src_nodata=src.nodata, dst_nodata=np.nan, resampling=resampling)
    dst_profile.update(count=1, dtype="float32", nodata=NODATA)
    return write_raster(out_path, dst, dst_profile)


# --------------------------------------------------------------------------- #
# HTTP (Skadi tile download, retrying)
# --------------------------------------------------------------------------- #
def download_file(url: str, dest: str, timeout: int = 300, retries: int = 4) -> bool:
    """Download a file to `dest` with retry/backoff. Follows redirects."""
    for attempt in range(1, retries + 1):
        try:
            log(f"GET {url}" + (f" (attempt {attempt})" if attempt > 1 else ""))
            req = urllib.request.Request(url, headers={"User-Agent": "viewshed-pipeline"})
            with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
            return True
        except Exception as exc:  # noqa: BLE001
            log(f"  download failed: {exc}")
            if os.path.exists(dest):
                os.remove(dest)
            if attempt < retries:
                time.sleep(2 * attempt)
    return False


# --------------------------------------------------------------------------- #
# Coordinate + grid geometry
# --------------------------------------------------------------------------- #
def to_utm(lon, lat, src_crs: str, dst_crs: str):
    """Transform lon/lat (scalars or arrays) to the projected CRS (x, y)."""
    from pyproj import Transformer
    tr = Transformer.from_crs(src_crs, dst_crs, always_xy=True)
    return tr.transform(lon, lat)


def xy_to_rowcol(transform, x, y):
    """Map projected x,y to fractional (row, col) in a raster's grid."""
    inv = ~transform
    col, row = inv * (x, y)
    return row, col


def rowcol_to_xy(transform, row, col):
    """Cell-centre projected x,y for (row, col)."""
    x, y = transform * (col + 0.5, row + 0.5)
    return x, y


def sample_along_line(dem: np.ndarray, transform, pts_xy, step_m: float):
    """Sample the DEM along a polyline given as projected (x,y) waypoints.

    Returns (dist_m, xs, ys, elev): 1-D arrays sampled every ~step_m along the
    route, elevations bilinearly interpolated from the DEM. NaN where off-grid.
    """
    pts = np.asarray(pts_xy, dtype="float64")
    seg = np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1]))
    total = float(seg.sum())
    n = max(int(round(total / step_m)) + 1, 2)
    d = np.linspace(0.0, total, n)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    xs = np.interp(d, cum, pts[:, 0])
    ys = np.interp(d, cum, pts[:, 1])
    elev = bilinear_sample(dem, transform, xs, ys)
    return d, xs, ys, elev


def bilinear_sample(arr: np.ndarray, transform, xs, ys) -> np.ndarray:
    """Bilinear-interpolate a raster at projected coordinates (arrays)."""
    xs = np.atleast_1d(np.asarray(xs, dtype="float64"))
    ys = np.atleast_1d(np.asarray(ys, dtype="float64"))
    rows, cols = xy_to_rowcol(transform, xs, ys)
    rows = rows - 0.5
    cols = cols - 0.5   # to pixel-centre index space
    h, w = arr.shape
    out = np.full(xs.shape, np.nan, dtype="float64")
    r0 = np.floor(rows).astype(int)
    c0 = np.floor(cols).astype(int)
    fr = rows - r0
    fc = cols - c0
    for i in range(xs.size):
        rr, cc = r0[i], c0[i]
        if rr < 0 or cc < 0 or rr + 1 >= h or cc + 1 >= w:
            continue
        v00 = arr[rr, cc]
        v01 = arr[rr, cc + 1]
        v10 = arr[rr + 1, cc]
        v11 = arr[rr + 1, cc + 1]
        if not np.all(np.isfinite([v00, v01, v10, v11])):
            # nearest finite fallback
            out[i] = v00 if np.isfinite(v00) else np.nan
            continue
        top = v00 * (1 - fc[i]) + v01 * fc[i]
        bot = v10 * (1 - fc[i]) + v11 * fc[i]
        out[i] = top * (1 - fr[i]) + bot * fr[i]
    return out


# --------------------------------------------------------------------------- #
# Line of sight (single sightline)
# --------------------------------------------------------------------------- #
def curvature_drop(dist_m: np.ndarray, earth_r: float, k: float) -> np.ndarray:
    """Apparent terrain drop from earth curvature+refraction over distance."""
    return (1.0 - k) * (dist_m ** 2) / (2.0 * earth_r)


def line_of_sight(dem: np.ndarray, transform, obs_xy, tgt_xy,
                  obs_h: float, tgt_h: float, res_m: float,
                  earth_r: float = 6371000.0, k: float = 0.13):
    """Is the target visible from the observer over the DEM terrain?

    Marches from observer to target sampling terrain, tracking the maximum
    elevation-angle blocked so far. The target is visible iff its own angle
    (target-top, curvature-corrected) exceeds every intervening terrain angle.

    Returns dict: visible(bool), obs_ground, tgt_ground, distance_m, and the
    profile arrays (dist, ground, sightline) for plotting.
    """
    ox, oy = obs_xy
    tx, ty = tgt_xy
    dist = float(np.hypot(tx - ox, ty - oy))
    n = max(int(dist / res_m) + 1, 2)
    d = np.linspace(0.0, dist, n)
    xs = np.linspace(ox, tx, n)
    ys = np.linspace(oy, ty, n)
    ground = bilinear_sample(dem, transform, xs, ys)
    drop = curvature_drop(d, earth_r, k)
    ground_corr = ground - drop            # curvature lowers distant terrain

    obs_ground = ground[0]
    tgt_ground = ground[-1]
    obs_elev = obs_ground + obs_h
    tgt_elev = tgt_ground + tgt_h - drop[-1]

    # elevation angle from observer to the top of the target
    tgt_angle = (tgt_elev - obs_elev) / max(dist, 1e-6)
    # max terrain angle among intervening samples (exclude the two endpoints)
    visible = True
    if n > 2:
        seg_d = d[1:-1]
        seg_angle = (ground_corr[1:-1] - obs_elev) / np.maximum(seg_d, 1e-6)
        seg_angle = seg_angle[np.isfinite(seg_angle)]
        if seg_angle.size and np.nanmax(seg_angle) >= tgt_angle:
            visible = False
    sightline = obs_elev + tgt_angle * d   # straight ray in corrected space
    return {
        "visible": bool(visible),
        "obs_ground": float(obs_ground) if np.isfinite(obs_ground) else None,
        "tgt_ground": float(tgt_ground) if np.isfinite(tgt_ground) else None,
        "distance_m": dist,
        "dist": d, "ground": ground, "sightline": sightline + drop,
    }


# --------------------------------------------------------------------------- #
# Sweep viewshed (DEM-based LOS fallback when qgis_process is unavailable)
# --------------------------------------------------------------------------- #
def sweep_viewshed(dem: np.ndarray, obs_rc, obs_h: float, tgt_h: float,
                   max_radius_px: float, res_m: float,
                   n_azimuths: int | None = None,
                   earth_r: float = 6371000.0, k: float = 0.13) -> np.ndarray:
    """Deterministic binned-horizon viewshed on a DEM array.

    Every cell within max_radius is assigned to an azimuth bin and processed in
    ascending distance order; a cell is visible iff the elevation angle to its
    (target-top, curvature-corrected) elevation is >= the running horizon angle
    for its bin, and it then raises that bin's terrain horizon. Unlike a raw
    ray-cast this covers *every* in-range cell (no gaps between rays). With
    n_azimuths defaulting to ~2π·radius the bin width is sub-pixel at the rim.
    O(N log N); fully reproducible (stable sort, so ties resolve identically).
    """
    h, w = dem.shape
    orow, ocol = int(round(obs_rc[0])), int(round(obs_rc[1]))
    require(0 <= orow < h and 0 <= ocol < w, "observer outside DEM")
    base = dem[orow, ocol]
    require(np.isfinite(base), "observer cell has no DEM value")
    obs_elev = base + obs_h

    R = int(np.ceil(max_radius_px))
    r0, r1 = max(orow - R, 0), min(orow + R + 1, h)
    c0, c1 = max(ocol - R, 0), min(ocol + R + 1, w)
    sub = dem[r0:r1, c0:c1]
    rr, cc = np.mgrid[r0:r1, c0:c1]
    dr = (rr - orow).astype("float64")
    dc = (cc - ocol).astype("float64")
    dist_px = np.hypot(dr, dc)
    within = (dist_px > 0) & (dist_px <= max_radius_px) & np.isfinite(sub)

    dist_m = dist_px * res_m
    safe = np.where(dist_m > 0, dist_m, 1.0)
    drop = curvature_drop(dist_m, earth_r, k)
    terr_angle = (sub - drop - obs_elev) / safe
    tgt_angle = (sub + tgt_h - drop - obs_elev) / safe

    n_bins = n_azimuths if n_azimuths else max(int(2.0 * np.pi * max_radius_px), 720)
    az = np.arctan2(dr, dc)                       # -pi..pi
    bin_idx = (((az + np.pi) / (2.0 * np.pi)) * n_bins).astype(np.int64) % n_bins

    flat_within = np.flatnonzero(within.ravel())
    d_flat = dist_px.ravel()[flat_within]
    order = flat_within[np.argsort(d_flat, kind="mergesort")]   # stable → deterministic
    b = bin_idx.ravel()
    ta = tgt_angle.ravel()
    te = terr_angle.ravel()

    horizon = np.full(n_bins, -np.inf, dtype="float64")
    vis_flat = np.zeros(sub.size, dtype=bool)
    for i in order:
        bi = b[i]
        if ta[i] >= horizon[bi]:
            vis_flat[i] = True
        if te[i] > horizon[bi]:
            horizon[bi] = te[i]

    vis = np.zeros((h, w), dtype="uint8")
    vis[r0:r1, c0:c1] = vis_flat.reshape(sub.shape).astype("uint8")
    vis[orow, ocol] = 1
    return vis
