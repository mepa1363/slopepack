"""site.dxf: real project coordinates, absolute heights, the layers the spec names."""

import ezdxf
import pytest

from slopepack.steps.package import package
from tests.test_package import _with_options


def _doc(lot):
    return ezdxf.readfile(lot.pack / "site.dxf")


def test_dxf_is_written_in_project_coordinates_with_the_spec_layers(lot) -> None:
    _with_options(lot)
    package(lot)
    msp = _doc(lot).modelspace()
    layers = {e.dxf.layer for e in msp}
    assert {"SPOT_ELEV", "PARCEL", "OPT_A_TERRACE", "OPT_A_WALL", "KEEP"} <= layers
    # terraces are closed polylines at their exact level, at the exact project coordinates
    terr = [e for e in msp if e.dxf.layer == "OPT_A_TERRACE" and e.dxftype() == "LWPOLYLINE"]
    assert sorted(t.dxf.elevation for t in terr) == [1000.7, 1000.7, 1002.0]
    low_rings = [t for t in terr if t.dxf.elevation == 1000.7]
    low, protected_hole = sorted(low_rings, key=lambda t: min(x for x, _ in t.get_points("xy")))
    assert protected_hole.closed
    assert set(protected_hole.get_points("xy")) == {
        (705004, 5659024),
        (705006, 5659024),
        (705006, 5659026),
        (705004, 5659026),
    }
    pts = [tuple(p) for p in low.get_points("xy")]
    assert len(pts) == 4 and set(pts) == {
        (705_002.0, 5_659_022.0),
        (705_012.0, 5_659_022.0),
        (705_012.0, 5_659_030.0),
        (705_002.0, 5_659_030.0),
    }
    assert low.closed


def test_wall_polyline_runs_between_the_project_coordinates(lot) -> None:
    _with_options(lot)
    package(lot)
    (wall,) = [
        e
        for e in _doc(lot).modelspace()
        if e.dxf.layer == "OPT_A_WALL" and e.dxftype() == "LWPOLYLINE"
    ]
    pts = [tuple(p) for p in wall.get_points("xy")]
    assert pts[0] == pytest.approx((705_012.0, 5_659_022.0), abs=1e-6)
    assert pts[-1] == pytest.approx((705_012.0, 5_659_030.0), abs=1e-6)


def test_spots_are_3d_points_at_their_absolute_height(lot) -> None:
    _with_options(lot)
    package(lot)
    pts = [e for e in _doc(lot).modelspace() if e.dxftype() == "POINT"]
    assert pts and all(900.0 < p.dxf.location.z < 1100.0 for p in pts)
    assert all(abs(p.dxf.location.x - 705_000) < 400 for p in pts)


def test_header_declares_metres_and_the_datum(lot) -> None:
    _with_options(lot)
    package(lot)
    doc = _doc(lot)
    assert doc.header["$INSUNITS"] == 6
    assert doc.header.custom_vars.get("CRS").startswith("EPSG:2955")
    assert "CGVD2013" in doc.header.custom_vars.get("VERTICAL_DATUM")


def test_contours_sit_at_their_elevation(lot) -> None:
    _with_options(lot)
    package(lot)
    cs = [e for e in _doc(lot).modelspace() if e.dxf.layer.startswith("EXIST_CONTOUR")]
    assert cs
    for c in cs:
        z = c.dxf.elevation
        assert z == pytest.approx(round(z / 0.1) * 0.1, abs=1e-6)


def test_wall_label_is_the_checks_json_value_with_permit_flag(lot) -> None:
    import json

    _with_options(lot)
    package(lot)
    w = json.loads((lot.work / "checks.json").read_text())["options"][0]["walls"][0]
    q = w["max_height_m"]
    texts = [
        e.dxf.text
        for e in _doc(lot).modelspace()
        if e.dxf.layer == "OPT_A_WALL" and e.dxftype() == "TEXT"
    ]
    (label,) = texts
    assert label.startswith("A-1 block") and f"{q['value']:.2f}" in label and "permit" in label
    assert "%%p" in label  # AutoCAD code for the plus-minus sign


def test_provenance_and_contour_interval_are_in_the_header(lot) -> None:
    _with_options(lot)
    package(lot)
    names = (
        [n for n in _doc(lot).header.custom_vars.properties]
        if hasattr(_doc(lot).header.custom_vars, "properties")
        else []
    )
    keys = {k for k, _ in names}
    assert any(k.startswith("PROV dem.") for k in keys) and "CONTOUR_INDEX" not in keys
    assert "CONTOUR_INTERVAL_M" in keys


def test_all_contours_share_one_layer_and_spot_labels_use_plus_minus_code(lot) -> None:
    _with_options(lot)
    package(lot)
    msp = _doc(lot).modelspace()
    assert not any(e.dxf.layer == "EXIST_CONTOUR_INDEX" for e in msp)
    assert any(
        "%%p" in e.dxf.text for e in msp if e.dxftype() == "TEXT" and e.dxf.layer == "SPOT_ELEV"
    )


def test_provenance_preserves_long_methods_and_design_records(lot) -> None:
    import json

    from slopepack.steps.check import check
    from slopepack.steps.derive import derive

    _with_options(lot)
    sidecar = lot.work / "dem.tif.provenance.json"
    data = json.loads(sidecar.read_text())
    method = "Synthetic analytic plane for provenance round trip. " * 12
    data["cells"]["measured"]["method"] = method
    data["cells"]["measured"]["sigma_v_m"] = 0.125
    sidecar.write_text(json.dumps(data))
    derive(lot)
    check(lot)
    package(lot)

    properties = _doc(lot).header.custom_vars.properties
    dem = [
        v for k, v in properties if k == "PROV dem.measured" or k.startswith("PROV dem.measured ")
    ]
    record = json.loads("".join(dem))
    assert record["method"] == method
    assert record["status"] == "measured"
    assert record["sigma_v_m"] == 0.125
    options = [
        v
        for k, v in properties
        if k == "PROV checks.options" or k.startswith("PROV checks.options ")
    ]
    assert json.loads("".join(options))["status"] == "designed"


def test_wall_label_records_why_permit_is_unknown(lot) -> None:
    from slopepack.packschema import Pack
    from slopepack.steps.dxf import write_dxf

    _with_options(lot)
    package(lot)
    pack = Pack.model_validate_json((lot.pack / "pack.json").read_bytes())
    wall = pack.checks.options[0].walls[0]
    wall.permit = None
    wall.reason = "no data under 3 samples"
    drawing = pack.options[0].walls[0]
    drawing.samples[:3] = [(at, None, None) for at, _, _ in drawing.samples[:3]]
    write_dxf(pack, lot.pack / "site.dxf")

    (label,) = [
        e.dxf.text
        for e in _doc(lot).modelspace()
        if e.dxf.layer == "OPT_A_WALL" and e.dxftype() == "TEXT"
    ]
    assert "highest known 1.30" in label
    assert "permit unknown (no data under 3 samples)" in label
