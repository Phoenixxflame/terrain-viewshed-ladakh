#!/usr/bin/env python3
"""
07_qgis_project.py — build a styled QGIS project (project.qgz) with PyQGIS.

Run with QGIS's own Python (see qgis_env.sh / run_all.sh). Adds, all styled:
  * DEM hillshade (grey) as the base
  * the binary viewshed (visible terrain, green, paletted)
  * the observer point (star)
  * the sightlines (green = clear, red = obstructed), from GeoJSON
  * the flight corridor and its terrain-violation segments
then saves project.qgz in EPSG:32643.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402

from qgis.core import (  # noqa: E402
    QgsApplication, QgsProject, QgsRasterLayer, QgsVectorLayer,
    QgsCoordinateReferenceSystem, QgsPalettedRasterRenderer,
    QgsSingleBandGrayRenderer, QgsContrastEnhancement,
    QgsSimpleLineSymbolLayer, QgsLineSymbol, QgsMarkerSymbol,
    QgsRuleBasedRenderer,
)
from qgis.PyQt.QtGui import QColor  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402


def add_hillshade(project, layers):
    if not os.path.exists(C.HILLSHADE):
        return
    rl = QgsRasterLayer(C.HILLSHADE, "Hillshade (SRTM 30 m)")
    if not rl.isValid():
        return
    prov = rl.dataProvider()
    ren = QgsSingleBandGrayRenderer(prov, 1)
    ce = QgsContrastEnhancement(prov.dataType(1))
    ce.setContrastEnhancementAlgorithm(QgsContrastEnhancement.StretchToMinimumMaximum)
    ce.setMinimumValue(0)
    ce.setMaximumValue(255)
    ren.setContrastEnhancement(ce)
    rl.setRenderer(ren)
    project.addMapLayer(rl)
    layers.append("hillshade")


def add_viewshed(project, layers):
    if not os.path.exists(C.VIEWSHED):
        return
    rl = QgsRasterLayer(C.VIEWSHED, "Viewshed — visible terrain")
    if not rl.isValid():
        return
    classes = [QgsPalettedRasterRenderer.Class(
        1, QColor(C.VISIBLE_COLOR), "visible")]
    rl.setRenderer(QgsPalettedRasterRenderer(rl.dataProvider(), 1, classes))
    rl.setOpacity(0.5)
    project.addMapLayer(rl)
    layers.append("viewshed")


def _load_geojson(path, name):
    vl = QgsVectorLayer(path, name, "ogr")
    return vl if vl.isValid() else None


def add_sightlines(project, layers):
    vl = _load_geojson(C.SIGHTLINES_GEOJSON, "Sightlines to targets")
    if not vl:
        return
    root = QgsRuleBasedRenderer(QgsLineSymbol())
    r = root.rootRule()
    for label, expr, color, dash in (
            ("clear", '"visible" = 1', C.CLEAR_LOS_COLOR, False),
            ("obstructed", '"visible" = 0', C.BLOCKED_LOS_COLOR, True)):
        sym = QgsLineSymbol.createSimple({"color": color, "width": "0.6"})
        sl = sym.symbolLayer(0)
        if dash:
            sl.setPenStyle(Qt.PenStyle.DashLine)
        rule = QgsRuleBasedRenderer.Rule(sym, filterExp=expr, label=label)
        r.appendChild(rule)
    vl.setRenderer(root)
    project.addMapLayer(vl)
    layers.append("sightlines")


def add_corridor(project, layers):
    vl = _load_geojson(C.CORRIDOR_GEOJSON, "Flight corridor")
    if vl:
        sym = QgsLineSymbol.createSimple({"color": C.CORRIDOR_COLOR, "width": "0.8"})
        vl.renderer().setSymbol(sym)
        project.addMapLayer(vl)
        layers.append("corridor")
    vv = _load_geojson(C.VIOLATIONS_GEOJSON, "Clearance violations")
    if vv and vv.featureCount() > 0:
        sym = QgsLineSymbol.createSimple(
            {"color": C.VIOLATION_COLOR, "width": "1.6"})
        vv.renderer().setSymbol(sym)
        project.addMapLayer(vv)
        layers.append("violations")


def add_observer(project, layers):
    vl = _load_geojson(C.OBSERVER_GEOJSON, "Observer OP")
    if not vl:
        return
    sym = QgsMarkerSymbol.createSimple(
        {"name": "star", "color": "black", "size": "5",
         "outline_color": "white", "outline_width": "0.4"})
    vl.renderer().setSymbol(sym)
    project.addMapLayer(vl)
    layers.append("observer")


def main() -> int:
    print("\n=== 07 — styled QGIS project (PyQGIS) ===", flush=True)
    prefix = os.environ.get("QGIS_PREFIX_PATH", "/usr")
    QgsApplication.setPrefixPath(prefix, True)
    qgs = QgsApplication([], False)
    qgs.initQgis()

    project = QgsProject.instance()
    project.setCrs(QgsCoordinateReferenceSystem(C.TARGET_CRS))
    layers = []
    add_observer(project, layers)
    add_corridor(project, layers)
    add_sightlines(project, layers)
    add_viewshed(project, layers)
    add_hillshade(project, layers)

    out = os.path.join(C.ROOT, "project.qgz")
    ok = project.write(out)
    qgs.exitQgis()
    if not ok or not os.path.exists(out):
        print(f"ERROR: failed to write {out}", file=sys.stderr)
        return 1
    print(f"  project.qgz written -> {out}", flush=True)
    print(f"  styled layers: {', '.join(layers)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
