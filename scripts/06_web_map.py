#!/usr/bin/env python3
"""
06_web_map.py — self-contained Leaflet map (folium): the observer viewshed as an
image overlay, coloured sightlines, the observer, and the flight corridor with
its terrain-violation segments, over OSM / satellite basemaps, plus a
headline-metrics legend. Output: web/index.html. Headless (no qgis2web plugin).
"""
import json
import os
import sys
import warnings

import numpy as np

warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import step_header, log, require  # noqa: E402


def _viewshed_overlay():
    """Reproject the binary viewshed to EPSG:4326 and colour visible cells."""
    import rasterio
    from rasterio.warp import calculate_default_transform, reproject, Resampling
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.image as mpimg

    with rasterio.open(C.VIEWSHED) as src:
        transform, w, h = calculate_default_transform(
            src.crs, "EPSG:4326", src.width, src.height, *src.bounds)
        dst = np.full((h, w), 255, dtype="uint8")
        reproject(rasterio.band(src, 1), dst, dst_transform=transform,
                  dst_crs="EPSG:4326", src_nodata=src.nodata, dst_nodata=255,
                  resampling=Resampling.nearest)
        left, top = transform.c, transform.f
        right, bottom = left + w * transform.a, top + h * transform.e

    r, g, b = (int(C.VISIBLE_COLOR[i:i + 2], 16) for i in (1, 3, 5))
    rgba = np.zeros((h, w, 4), dtype="uint8")
    vis = dst == 1
    rgba[vis] = (r, g, b, 170)
    png = os.path.join(C.WEB, "viewshed_overlay.png")
    mpimg.imsave(png, rgba)
    return png, [[bottom, left], [top, right]]


def main() -> int:
    step_header("06 — interactive web map (folium/Leaflet)")
    import folium
    require(os.path.exists(C.VIEWSHED), "run scripts/02_viewshed.py first")
    metrics = json.load(open(C.METRICS_JSON))

    center = [C.OBSERVER["lat"], C.OBSERVER["lon"]]
    m = folium.Map(location=center, zoom_start=11, tiles=None)
    folium.TileLayer("OpenStreetMap", name="OpenStreetMap").add_to(m)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/"
              "World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri World Imagery", name="Satellite", overlay=False).add_to(m)

    png, bounds = _viewshed_overlay()
    folium.raster_layers.ImageOverlay(
        image=png, bounds=bounds, opacity=0.6,
        name="Viewshed (visible terrain)").add_to(m)

    # sightlines
    sl = folium.FeatureGroup(name="Sightlines to targets")
    for f in json.load(open(C.SIGHTLINES_GEOJSON))["features"]:
        p = f["properties"]
        col = C.CLEAR_LOS_COLOR if p["visible"] else C.BLOCKED_LOS_COLOR
        coords = [[c[1], c[0]] for c in f["geometry"]["coordinates"]]
        folium.PolyLine(coords, color=col, weight=3,
                        dash_array=None if p["visible"] else "6,6",
                        tooltip=(f"{p['name']}: "
                                 f"{'VISIBLE' if p['visible'] else 'OBSTRUCTED'} "
                                 f"({p['distance_km']} km)")).add_to(sl)
        folium.CircleMarker(coords[-1], radius=4, color=col, fill=True,
                            fill_opacity=1, tooltip=p["name"]).add_to(sl)
    sl.add_to(m)

    # corridor + violations
    cor = json.load(open(C.CORRIDOR_GEOJSON))["features"][0]
    coords = [[c[1], c[0]] for c in cor["geometry"]["coordinates"]]
    folium.PolyLine(coords, color=C.CORRIDOR_COLOR, weight=4,
                    tooltip=f"Flight corridor — {cor['properties']['length_km']} km "
                            f"@ {cor['properties']['flight_alt_msl_m']:.0f} m MSL",
                    name="Flight corridor").add_to(m)
    vio = folium.FeatureGroup(name="Terrain-clearance violations")
    for f in json.load(open(C.VIOLATIONS_GEOJSON))["features"]:
        p = f["properties"]
        vc = [[c[1], c[0]] for c in f["geometry"]["coordinates"]]
        folium.PolyLine(vc, color=C.VIOLATION_COLOR, weight=7, opacity=0.9,
                        tooltip=(f"VIOLATION {p['start_km']}–{p['end_km']} km, "
                                 f"min clearance {p['min_clearance_m']} m")).add_to(vio)
    vio.add_to(m)

    # observer
    folium.Marker(
        center, tooltip=C.OBSERVER["name"],
        icon=folium.Icon(color="black", icon="star", prefix="fa")).add_to(m)

    _legend(m, metrics)
    folium.LayerControl(collapsed=False).add_to(m)

    out = os.path.join(C.WEB, "index.html")
    m.save(out)
    require(os.path.getsize(out) > 0, "web/index.html is empty")
    log(f"web map -> {out} ({os.path.getsize(out)//1024} KB)")
    return 0


def _legend(m, metrics):
    import folium
    vm, cs = metrics["viewshed"], metrics["corridor"]
    sm = metrics["sightlines"]
    rows = [
        ("Visible area", f"{vm['visible_area_km2']} km²"),
        ("% of 25 km disc", f"{vm['pct_of_range_visible']}%"),
        ("Observer eye elev", f"{vm['observer_eye_elev_m']} m"),
        ("Sightlines clear", f"{sm['n_visible']}/{sm['n_targets']}"),
        ("Corridor length", f"{cs['length_km']} km"),
        ("Min clearance", f"{cs['min_clearance_m']} m"),
        ("Violation segments", f"{cs['n_violation_segments']}"),
    ]
    body = "".join(
        f"<tr><td style='padding-right:10px'>{k}</td>"
        f"<td style='text-align:right'><b>{v}</b></td></tr>" for k, v in rows)
    html = f"""
    <div style="position: fixed; bottom: 24px; left: 24px; z-index: 9999;
        background: white; padding: 12px 14px; border: 1px solid #999;
        border-radius: 6px; font: 13px/1.4 system-ui, sans-serif;
        box-shadow: 0 1px 6px rgba(0,0,0,.3); max-width: 340px;">
      <div style="font-weight:700; margin-bottom:6px;">
        Terrain viewshed &amp; flight-corridor — Leh, Ladakh</div>
      <table>{body}</table>
      <div style="margin-top:8px;">
        <span style="display:inline-block;width:12px;height:12px;
          background:{C.VISIBLE_COLOR};opacity:.7;margin-right:6px"></span>visible
        <span style="display:inline-block;width:12px;height:3px;
          background:{C.CLEAR_LOS_COLOR};margin:0 6px 3px 12px"></span>clear LOS
        <span style="display:inline-block;width:12px;height:3px;
          background:{C.BLOCKED_LOS_COLOR};margin:0 6px 3px 12px"></span>blocked</div>
      <div style="margin-top:4px;">
        <span style="display:inline-block;width:12px;height:3px;
          background:{C.CORRIDOR_COLOR};margin:0 6px 3px 0"></span>corridor
        <span style="display:inline-block;width:12px;height:4px;
          background:{C.VIOLATION_COLOR};margin:0 6px 3px 12px"></span>violation</div>
      <div style="margin-top:6px; color:#666; font-size:11px;">
        SRTM 30 m · EPSG:32643 · viewshed via qgis_process (gdal:viewshed).<br>
        Deterministic: identical inputs → identical result.
      </div>
    </div>"""
    m.get_root().html.add_child(folium.Element(html))


if __name__ == "__main__":
    sys.exit(main())
