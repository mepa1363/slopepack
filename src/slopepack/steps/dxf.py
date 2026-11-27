"""site.dxf: the pack's vectors in real project coordinates (EPSG:2955 E/N, CGVD2013 heights).

Built from the validated pack so the DXF and the viewer cannot disagree. Heights are absolute:
contours and terraces are polylines at their elevation, spot heights are 3D points with a label.
"""

from pathlib import Path

import ezdxf
from ezdxf.document import Drawing

from slopepack.packschema import Pack

INSUNITS_METRES = 6
LAYERS = {
    "EXIST_CONTOUR": 3,
    "EXIST_CONTOUR_INDEX": 94,
    "SPOT_ELEV": 1,
    "PARCEL": 5,
    "FOOTPRINT": 8,
    "KEEP": 6,
}
OPTION_COLOURS = {"A": 30, "B": 140, "C": 200}


def _abs(pts: list[tuple[float, float]], e: float, n: float) -> list[tuple[float, float]]:
    return [(x + e, y + n) for x, y in pts]


def _polygons(msp, polys, layer: str, e: float, n: float, elevation: float = 0.0) -> None:
    for rings in polys:
        for ring in rings:
            msp.add_lwpolyline(
                _abs(ring, e, n), close=True, dxfattribs={"layer": layer, "elevation": elevation}
            )


def build_dxf(pack: Pack) -> Drawing:
    e, n = pack.origin.e, pack.origin.n
    doc = ezdxf.new("R2018", setup=True)
    doc.header["$INSUNITS"] = INSUNITS_METRES
    doc.header["$MEASUREMENT"] = 1
    custom = doc.header.custom_vars
    custom.append("CRS", f"{pack.origin.crs} (horizontal, metres)")
    custom.append("VERTICAL_DATUM", f"{pack.origin.vdatum} (metres)")
    custom.append(
        "NOT_A_SURVEY", "Heights carry the stated uncertainty in the pack; not a legal survey"
    )
    for name, colour in LAYERS.items():
        doc.layers.add(name, color=colour)
    msp = doc.modelspace()
    for c in pack.layers.contours:
        layer = "EXIST_CONTOUR_INDEX" if c.index else "EXIST_CONTOUR"
        line = msp.add_lwpolyline(
            _abs(c.line, e, n), dxfattribs={"layer": layer, "elevation": c.elev}
        )
        if c.status == "inferred":
            line.dxf.linetype = "DASHED"
    for s in pack.layers.spots:
        msp.add_point((s.x + e, s.y + n, s.h), dxfattribs={"layer": "SPOT_ELEV"})
        label = f"{s.h:.2f} ±{s.sigma_v_m:.2f}" + (" inferred" if s.status == "inferred" else "")
        msp.add_text(
            label,
            height=0.4,
            dxfattribs={"layer": "SPOT_ELEV", "insert": (s.x + e + 0.3, s.y + n, s.h)},
        )
    _polygons(msp, pack.layers.parcel.polygons, "PARCEL", e, n)
    for f in pack.layers.footprints:
        _polygons(msp, f.polygons, "FOOTPRINT", e, n)
    for k in pack.keep:
        _polygons(msp, k.polygons, "KEEP", e, n)
    for o in pack.options:
        colour = OPTION_COLOURS[o.option]
        t_layer, w_layer = f"OPT_{o.option}_TERRACE", f"OPT_{o.option}_WALL"
        doc.layers.add(t_layer, color=colour)
        doc.layers.add(w_layer, color=colour)
        for t in o.terraces:
            _polygons(msp, t.polygons, t_layer, e, n, elevation=t.level_m)
        for w in o.walls:
            pts = _abs(w.coords, e, n)
            msp.add_lwpolyline(pts, dxfattribs={"layer": w_layer})
            heights = [h for _, h, _ in w.samples if h is not None]
            tag = f"{w.id} {w.type}" + (f" max {max(heights):.2f} m" if heights else "")
            msp.add_text(tag, height=0.4, dxfattribs={"layer": w_layer, "insert": pts[0]})
    return doc


def write_dxf(pack: Pack, path: Path) -> None:
    doc = build_dxf(pack)
    tmp = path.with_suffix(".dxf.tmp")
    doc.saveas(tmp)
    tmp.replace(path)
