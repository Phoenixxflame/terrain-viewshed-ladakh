#!/usr/bin/env python3
"""
05_figures.py — publication figures:
  figures/viewshed_map.png     hillshade + visible/hidden viewshed, observer,
                               coloured sightlines and the flight corridor.
  figures/corridor_profile.png terrain-clearance profile: terrain fill, flight
                               altitude, safety margin, flagged violation spans.
  figures/sightline_profiles.png  two example terrain profiles along sightlines
                               (one clear, one obstructed) with the line of sight.
All read the deterministic outputs of steps 02–04.
"""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import (  # noqa: E402
    step_header, log, require, read_raster, to_utm, line_of_sight,
    sample_along_line)


def _hillshade(dem, res, az=315, alt=45):
    """Numpy hillshade fallback if gdal:hillshade output is absent."""
    az = np.deg2rad(360.0 - az + 90.0)
    alt = np.deg2rad(alt)
    dy, dx = np.gradient(dem, res)
    slope = np.pi / 2.0 - np.arctan(np.hypot(dx, dy))
    aspect = np.arctan2(-dx, dy)
    hs = (np.sin(alt) * np.sin(slope) +
          np.cos(alt) * np.cos(slope) * np.cos(az - aspect))
    return np.clip(hs, 0, 1)


def viewshed_map(dem, prof, metrics):
    t = prof["transform"]
    h, w = dem.shape
    extent = [t.c, t.c + w * t.a, t.f + h * t.e, t.f]  # xmin,xmax,ymin,ymax

    if os.path.exists(C.HILLSHADE):
        hs, _ = read_raster(C.HILLSHADE)
        hs = hs / 255.0 if np.nanmax(hs) > 1.5 else hs
    else:
        hs = _hillshade(np.nan_to_num(dem, nan=np.nanmin(dem)), C.TARGET_RES)

    vs, _ = read_raster(C.VIEWSHED)          # 0/1, 255 nodata->nan
    fig, ax = plt.subplots(figsize=(9, 8.6))
    ax.imshow(hs, cmap="gray", extent=extent, origin="upper", zorder=0)

    # hidden (in-range not visible) faint red; visible green
    vis = vs == 1
    ax.imshow(np.ma.masked_where(~vis, vis), cmap=matplotlib.colors.ListedColormap(
        [C.VISIBLE_COLOR]), extent=extent, origin="upper", alpha=0.45, zorder=1)

    ox, oy = C.observer_xy()
    ax.plot(ox, oy, marker="*", color=C.OBSERVER_COLOR, markersize=18,
            markeredgecolor="white", markeredgewidth=1.2, zorder=5,
            label="Observer OP")

    # sightlines
    sl = json.load(open(C.SIGHTLINES_GEOJSON))
    for f in sl["features"]:
        c = f["geometry"]["coordinates"]
        p0 = to_utm(c[0][0], c[0][1], C.SOURCE_CRS, C.TARGET_CRS)
        p1 = to_utm(c[1][0], c[1][1], C.SOURCE_CRS, C.TARGET_CRS)
        col = C.CLEAR_LOS_COLOR if f["properties"]["visible"] else C.BLOCKED_LOS_COLOR
        ls = "-" if f["properties"]["visible"] else "--"
        ax.plot([p0[0], p1[0]], [p0[1], p1[1]], color=col, lw=1.6, ls=ls, zorder=4)
        ax.plot(p1[0], p1[1], "o", color=col, ms=5, mec="white", mew=0.6, zorder=4)

    # corridor + violations
    cor = json.load(open(C.CORRIDOR_GEOJSON))["features"][0]["geometry"]["coordinates"]
    cx, cy = zip(*[to_utm(a, b, C.SOURCE_CRS, C.TARGET_CRS) for a, b in cor])
    ax.plot(cx, cy, color=C.CORRIDOR_COLOR, lw=2.2, zorder=3, label="Flight corridor")
    vio = json.load(open(C.VIOLATIONS_GEOJSON))
    for f in vio["features"]:
        vc = f["geometry"]["coordinates"]
        vx, vy = zip(*[to_utm(a, b, C.SOURCE_CRS, C.TARGET_CRS) for a, b in vc])
        ax.plot(vx, vy, color=C.VIOLATION_COLOR, lw=4.5, alpha=0.9, zorder=3)

    vm = metrics["viewshed"]
    ax.set_title(
        f"Viewshed from {C.OBSERVER['name']} — {vm['visible_area_km2']} km² "
        f"visible ({vm['pct_of_range_visible']}% of the "
        f"{vm['max_radius_km']:.0f} km disc)\n{C.STUDY_AREA} · SRTM 30 m · "
        f"{C.TARGET_CRS} · gdal:viewshed", fontsize=10)
    ax.set_xlabel("Easting (m)")
    ax.set_ylabel("Northing (m)")
    legend = [
        Line2D([0], [0], marker="*", color="w", markerfacecolor="k", ms=14,
               label="Observer OP"),
        Patch(facecolor=C.VISIBLE_COLOR, alpha=0.5, label="Visible terrain"),
        Line2D([0], [0], color=C.CLEAR_LOS_COLOR, lw=2, label="Clear sightline"),
        Line2D([0], [0], color=C.BLOCKED_LOS_COLOR, lw=2, ls="--",
               label="Obstructed sightline"),
        Line2D([0], [0], color=C.CORRIDOR_COLOR, lw=2.2, label="Flight corridor"),
        Line2D([0], [0], color=C.VIOLATION_COLOR, lw=4, label="Clearance violation"),
    ]
    ax.legend(handles=legend, loc="lower left", fontsize=8, framealpha=0.9)
    ax.set_aspect("equal")
    fig.tight_layout()
    out = os.path.join(C.FIGURES, "viewshed_map.png")
    fig.savefig(out, dpi=140)
    plt.close(fig)
    log(f"viewshed map -> {out}")


def corridor_profile(metrics):
    import pandas as pd
    df = pd.read_csv(C.CORRIDOR_CSV)
    cs = metrics["corridor"]
    d = df["dist_km"].values
    terr = df["terrain_m"].values
    alt = cs["flight_alt_msl_m"]
    clr = df["clearance_m"].values
    below = df["below_margin"].values.astype(bool)

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(11, 7), sharex=True,
        gridspec_kw={"height_ratios": [2, 1]})

    ax1.fill_between(d, terr, terr.min() - 100, color="#c8b89a", zorder=1)
    ax1.plot(d, terr, color="#6b5a3e", lw=1.0, label="Terrain (SRTM 30 m)")
    ax1.axhline(alt, color=C.CORRIDOR_COLOR, lw=2,
                label=f"Flight altitude {alt:.0f} m MSL")
    ax1.fill_between(d, alt - C.SAFETY_MARGIN_M, alt, color=C.CORRIDOR_COLOR,
                     alpha=0.12, label=f"Safety margin ({C.SAFETY_MARGIN_M:.0f} m)")
    # highlight where terrain breaks the margin band
    ax1.fill_between(d, terr, alt, where=below, color=C.VIOLATION_COLOR,
                     alpha=0.35, label="Clearance violation")
    ax1.plot(cs["min_clearance_at_km"], terr[np.argmin(clr)], "v",
             color=C.VIOLATION_COLOR, ms=11, zorder=5)
    ax1.set_ylabel("Elevation (m MSL)")
    ax1.set_ylim(terr.min() - 100, max(alt, terr.max()) + 150)
    ax1.legend(loc="upper right", fontsize=8, ncol=2)
    ax1.set_title(
        f"Flight-corridor terrain clearance — min {cs['min_clearance_m']} m "
        f"at {cs['min_clearance_at_km']} km over the {cs['length_km']} km route "
        f"({cs['n_violation_segments']} violation segment(s))", fontsize=10)

    ax2.axhline(0, color="k", lw=0.6)
    ax2.axhline(C.SAFETY_MARGIN_M, color=C.CORRIDOR_COLOR, lw=1, ls="--",
                label=f"margin {C.SAFETY_MARGIN_M:.0f} m")
    ax2.plot(d, clr, color="#333", lw=1.1)
    ax2.fill_between(d, clr, 0, where=clr >= C.SAFETY_MARGIN_M,
                     color=C.CLEAR_LOS_COLOR, alpha=0.30)
    ax2.fill_between(d, clr, 0, where=clr < C.SAFETY_MARGIN_M,
                     color=C.VIOLATION_COLOR, alpha=0.40)
    ax2.set_ylabel("Clearance (m)")
    ax2.set_xlabel("Distance along corridor (km)")
    ax2.legend(loc="upper right", fontsize=8)
    fig.tight_layout()
    out = os.path.join(C.FIGURES, "corridor_profile.png")
    fig.savefig(out, dpi=140)
    plt.close(fig)
    log(f"corridor profile -> {out}")


def sightline_profiles(dem, prof):
    t = prof["transform"]
    obs_xy = C.observer_xy()
    # pick one clear + one obstructed target for illustration
    sl = json.load(open(C.SIGHTLINES_GEOJSON))["features"]
    clear = next((f for f in sl if f["properties"]["visible"]), None)
    block = next((f for f in sl if not f["properties"]["visible"]), None)
    picks = [p for p in (clear, block) if p]
    if not picks:
        return
    fig, axes = plt.subplots(len(picks), 1, figsize=(10, 3.2 * len(picks)))
    if len(picks) == 1:
        axes = [axes]
    for ax, f in zip(axes, picks):
        name = f["properties"]["name"]
        c = f["geometry"]["coordinates"][1]
        txy = to_utm(c[0], c[1], C.SOURCE_CRS, C.TARGET_CRS)
        los = line_of_sight(dem, t, obs_xy, txy, C.OBSERVER_HEIGHT_M, 0.0,
                            C.TARGET_RES, C.EARTH_RADIUS_M, C.REFRACTION_K)
        dk = los["dist"] / 1000.0
        ax.fill_between(dk, los["ground"], np.nanmin(los["ground"]) - 50,
                        color="#c8b89a")
        ax.plot(dk, los["ground"], color="#6b5a3e", lw=1.0, label="Terrain")
        col = C.CLEAR_LOS_COLOR if los["visible"] else C.BLOCKED_LOS_COLOR
        ax.plot(dk, los["sightline"], color=col, lw=1.6,
                label="Line of sight" + (" (clear)" if los["visible"] else " (obstructed)"))
        ax.set_title(f"Sightline: {C.OBSERVER['name']} → {name}  "
                     f"({los['distance_m']/1000:.1f} km, "
                     f"{'VISIBLE' if los['visible'] else 'OBSTRUCTED'})", fontsize=9)
        ax.set_ylabel("Elev (m)")
        ax.legend(loc="upper right", fontsize=8)
    axes[-1].set_xlabel("Distance from observer (km)")
    fig.tight_layout()
    out = os.path.join(C.FIGURES, "sightline_profiles.png")
    fig.savefig(out, dpi=140)
    plt.close(fig)
    log(f"sightline profiles -> {out}")


def main() -> int:
    step_header("05 — figures")
    require(os.path.exists(C.VIEWSHED), "run scripts/02_viewshed.py first")
    require(os.path.exists(C.METRICS_JSON), "run steps 02–04 first")
    dem, prof = read_raster(C.DEM)
    metrics = json.load(open(C.METRICS_JSON))
    viewshed_map(dem, prof, metrics)
    corridor_profile(metrics)
    sightline_profiles(dem, prof)
    return 0


if __name__ == "__main__":
    sys.exit(main())
