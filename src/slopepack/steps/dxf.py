"""site.dxf: the pack's vectors in real project coordinates (EPSG:2955 E/N, CGVD2013 heights).

Built from the validated pack so the DXF and the viewer cannot disagree. Heights are absolute:
contours and terraces are polylines at their elevation, spot heights are 3D points with a label.
"""

import json
from pathlib import Path

import ezdxf
from ezdxf import zoom
from ezdxf.document import Drawing
from pydantic import BaseModel

from slopepack.packschema import Pack, PackWall

INSUNITS_METRES = 6
LAYERS = {
    "EXIST_CONTOUR": 3,
    "SPOT_ELEV": 1,
    "PARCEL": 5,
    "FOOTPRINT": 8,
    "KEEP": 6,
}
OPTION_COLOURS = {"A": 30, "B": 140, "C": 200}


def _abs(pts: list[tuple[float, float]], e: float, n: float) -> list[tuple[float, float]]:
    return [(x + e, y + n) for x, y in pts]


def _open_ring(ring: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """A closed polyline must not repeat its first vertex."""
    return list(ring[:-1]) if len(ring) > 1 and ring[0] == ring[-1] else list(ring)


def _wall_label(pack: Pack, option: str, wall: PackWall) -> str:
    """Height and permit flag come from checks.json, never recomputed here."""
    label = f"{wall.id} {wall.type}"
    for oc in pack.checks.options if pack.checks else []:
        for w in oc.walls:
            if oc.option == option and w.id == wall.id:
                q = w.max_height_m
                permit = {
                    True: "permit review required",
                    False: "below permit screen",
                    None: "permit unknown",
                }[w.permit]
                if w.reason:
                    permit += f" ({w.reason})"
                if q.value is None:
                    return f"{label} height unknown ({q.reason}), {permit}"
                sig = f" %%p{q.sigma:.2f}" if q.sigma is not None else ""
                rng = (
                    f" ({q.low:.2f} to {q.high:.2f})"
                    if q.low is not None and q.high is not None
                    else ""
                )
                comb = ""
                if w.combined_with and w.combined_height_m.value is not None:
                    others = "+".join(w.combined_with)
                    comb = f", combined {w.combined_height_m.value:.2f} m with {others}"
                partial = any(height is None for _, height, _ in wall.samples)
                height = "highest known" if partial else "max"
                return f"{label} {height} {q.value:.2f}{sig} m{rng}{comb}, {permit}"
    return f"{label} height not checked"


def _polygons(msp, polys, layer: str, e: float, n: float, elevation: float = 0.0) -> None:
    for rings in polys:
        for ring in rings:
            msp.add_lwpolyline(
                _abs(_open_ring(ring), e, n),
                close=True,
                dxfattribs={"layer": layer, "elevation": elevation},
            )


def _header_record(doc: Drawing, name: str, record: BaseModel) -> None:
    value = json.dumps(record.model_dump(mode="json", exclude_none=True), separators=(",", ":"))
    # DXF string values are limited to 255 bytes. ASCII JSON splits safely by character.
    for offset in range(0, len(value), 250):
        key = name if offset == 0 else f"{name} {offset // 250 + 1}"
        doc.header.custom_vars.append(key, value[offset : offset + 250])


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
    for layer, classes in pack.provenance.items():
        for cls, p in classes.items():
            _header_record(doc, f"PROV {layer}.{cls}", p)
    if pack.checks:
        for key, record in pack.checks.provenance.items():
            _header_record(doc, f"PROV checks.{key}", record)
        for key, rule in pack.checks.rules.items():
            _header_record(doc, f"RULE {key}", rule)
    intervals = sorted({c.interval_m for c in pack.layers.contours})
    if intervals:
        custom.append("CONTOUR_INTERVAL_M", ", ".join(f"{i:g}" for i in intervals))
    for name, colour in LAYERS.items():
        doc.layers.add(name, color=colour)
    msp = doc.modelspace()
    for c in pack.layers.contours:
        line = msp.add_lwpolyline(
            _abs(c.line, e, n), dxfattribs={"layer": "EXIST_CONTOUR", "elevation": c.elev}
        )
        if c.index:
            line.dxf.lineweight = 50  # index contours: heavier, same layer
        if c.status == "inferred":
            line.dxf.linetype = "DASHED"
    for s in pack.layers.spots:
        msp.add_point((s.x + e, s.y + n, s.h), dxfattribs={"layer": "SPOT_ELEV"})
        label = f"{s.h:.2f} %%p{s.sigma_v_m:.2f}" + (" inferred" if s.status == "inferred" else "")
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
            tag = _wall_label(pack, o.option, w)
            msp.add_text(tag, height=0.4, dxfattribs={"layer": w_layer, "insert": pts[0]})
    zoom.extents(msp)
    return doc


def write_dxf(pack: Pack, path: Path) -> None:
    doc = build_dxf(pack)
    tmp = path.with_suffix(".dxf.tmp")
    doc.saveas(tmp)
    tmp.replace(path)
