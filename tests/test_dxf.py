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
    assert sorted(t.dxf.elevation for t in terr) == [1000.7, 1002.0]
    low = next(t for t in terr if t.dxf.elevation == 1000.7)
    assert {tuple(p) for p in low.get_points("xy")} == {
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
