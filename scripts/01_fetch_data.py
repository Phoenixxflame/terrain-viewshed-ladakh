#!/usr/bin/env python3
"""
01_fetch_data.py — acquire the DEM (open data, cached) and put it on the
analysis grid.

  DEM (REQUIRED): AWS Terrain Tiles "Skadi" SRTM 30 m, mosaicked + clipped to the
  AOI -> data/raw/dem.tif (EPSG:4326), then reprojected to EPSG:32643 @ 30 m ->
  data/processed/dem_utm.tif (the canonical grid every later step aligns to).

Idempotent: anything already present is reused, never re-downloaded.
"""
import gzip
import os
import sys

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.merge import merge
from rasterio.warp import calculate_default_transform, reproject
from rasterio.windows import from_bounds

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import (  # noqa: E402
    step_header, log, require, write_raster, download_file, NODATA)

AOI = (C.AOI["west"], C.AOI["south"], C.AOI["east"], C.AOI["north"])


def fetch_dem() -> None:
    if os.path.exists(C.DEM_RAW):
        log(f"DEM cached: {C.DEM_RAW}")
        return
    tile_paths = []
    for tile in C.SKADI_TILES:
        hgt = os.path.join(C.RAW, f"{tile}.hgt")
        if not os.path.exists(hgt):
            gz = hgt + ".gz"
            url = C.SKADI_URL.format(row=tile[:3], tile=tile)
            require(download_file(url, gz), f"could not download DEM tile {tile}")
            with gzip.open(gz, "rb") as fin, open(hgt, "wb") as fout:
                fout.write(fin.read())
            os.remove(gz)
        tile_paths.append(hgt)

    srcs = [rasterio.open(p) for p in tile_paths]
    mosaic, transform = merge(srcs)
    meta = srcs[0].meta.copy()
    for s in srcs:
        s.close()

    full_h, full_w = mosaic.shape[1], mosaic.shape[2]
    win = from_bounds(*AOI, transform).round_offsets().round_lengths()
    r0, c0 = max(int(win.row_off), 0), max(int(win.col_off), 0)
    r1 = min(r0 + int(win.height), full_h)
    c1 = min(c0 + int(win.width), full_w)
    clip = mosaic[:, r0:r1, c0:c1]
    clip_transform = rasterio.windows.transform(
        rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0), transform)
    meta.update(driver="GTiff", height=clip.shape[1], width=clip.shape[2],
                transform=clip_transform, crs="EPSG:4326", count=1,
                dtype="int16", nodata=-32768, compress="deflate", tiled=True)
    with rasterio.open(C.DEM_RAW, "w", **meta) as dst:
        dst.write(clip[0], 1)
    log(f"DEM saved: {C.DEM_RAW} ({clip.shape[2]}x{clip.shape[1]} px, EPSG:4326)")


def reproject_dem() -> None:
    if os.path.exists(C.DEM):
        log(f"analysis grid cached: {C.DEM}")
        return
    with rasterio.open(C.DEM_RAW) as src:
        transform, width, height = calculate_default_transform(
            src.crs, C.TARGET_CRS, src.width, src.height, *src.bounds,
            resolution=C.TARGET_RES)
        dst = np.full((height, width), np.nan, dtype="float32")
        reproject(source=rasterio.band(src, 1), destination=dst,
                  src_transform=src.transform, src_crs=src.crs,
                  dst_transform=transform, dst_crs=C.TARGET_CRS,
                  src_nodata=src.nodata, dst_nodata=np.nan,
                  resampling=Resampling.bilinear)
        prof = src.profile.copy()
    prof.update(crs=C.TARGET_CRS, transform=transform, width=width,
                height=height, dtype="float32", nodata=NODATA, count=1)
    write_raster(C.DEM, dst, prof)
    finite = dst[np.isfinite(dst)]
    log(f"analysis grid: {C.DEM} ({width}x{height} @ {C.TARGET_RES} m, "
        f"{C.TARGET_CRS}); elevation {finite.min():.0f}..{finite.max():.0f} m")


def main() -> int:
    step_header("01 — fetch DEM + build analysis grid")
    fetch_dem()
    reproject_dem()
    return 0


if __name__ == "__main__":
    sys.exit(main())
