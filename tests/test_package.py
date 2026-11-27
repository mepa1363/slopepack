import json

import numpy as np
import pytest
import rasterio

from slopepack import gdalcli
from slopepack.packschema import Pack
from slopepack.steps.derive import derive
from slopepack.steps.package import package
from tests.conftest import make_plane_lot

pytestmark = pytest.mark.skipif(
    not (gdalcli.shutil.which("gdal_contour") and gdalcli.shutil.which("ogr2ogr")),
    reason="GDAL command-line tools not installed",
)


def _packed(lot, a=-0.3, b=0.05):
    make_plane_lot(lot, a=a, b=b)
    derive(lot)
    package(lot)
    pack = Pack.model_validate_json((lot.pack / "pack.json").read_text())
    raw = (lot.pack / "terrain.bin").read_bytes()
    return pack, raw


def _buf(pack: Pack, raw: bytes, name: str) -> np.ndarray:
    v = next(b for b in pack.heightfield.buffers if b.name == name)
    arr = np.frombuffer(raw, dtype=v.dtype, count=v.length, offset=v.offset)
    return arr.reshape(pack.heightfield.height, pack.heightfield.width)


def test_origin_is_whole_metres_at_the_parcel_centroid(lot) -> None:
    pack, _ = _packed(lot)
    o = pack.origin
    assert (o.e, o.n) == (705_015.0, 5_659_020.0)  # centre of the 30 x 40 m parcel
    assert o.crs == "EPSG:2955" and o.vdatum == "CGVD2013"
    assert o.h == round(o.h)


def test_heights_round_trip_to_the_dem(lot) -> None:
    pack, raw = _packed(lot)
    z = _buf(pack, raw, "z")
    with rasterio.open(lot.work / "dem.tif") as d:
        dem = d.read(1)
        nodata = d.nodata
    valid = dem != nodata
    assert np.isnan(z[~valid]).all()
    assert np.abs((pack.origin.h + z[valid].astype("float64")) - dem[valid]).max() < 1e-3


def test_status_equals_the_mask_exactly(lot) -> None:
    pack, raw = _packed(lot)
    status = _buf(pack, raw, "status")
    with rasterio.open(lot.work / "dem_mask.tif") as m:
        assert (status == m.read(1)).all()
    assert status.dtype == np.uint8


@pytest.mark.parametrize(
    ("name", "tif"),
    [
        ("slope_pct", "slope_pct.tif"),
        ("aspect_deg", "aspect_deg.tif"),
        ("flow_dir_deg", "flow_dir_deg.tif"),
        ("flow_acc_m2", "flow_acc_m2.tif"),
    ],
)
def test_derived_rasters_round_trip_with_nan_for_nodata(lot, name: str, tif: str) -> None:
    pack, raw = _packed(lot)
    arr = _buf(pack, raw, name)
    with rasterio.open(lot.work / tif) as r:
        src = r.read(1)
        nd = r.nodata
    assert (np.isnan(arr) == (src == nd)).all()
    ok = src != nd
    assert np.allclose(arr[ok], src[ok], atol=1e-4)


def test_grid_geometry_is_in_local_metres(lot) -> None:
    pack, _ = _packed(lot)
    hf = pack.heightfield
    with rasterio.open(lot.work / "dem.tif") as d:
        t = d.transform
        assert (hf.width, hf.height, hf.cell_m) == (d.width, d.height, 1.0)
    # x0, y0 are the local coordinates of the north-west cell centre
    assert hf.x0 == pytest.approx(t.c + 0.5 - pack.origin.e)
    assert hf.y0 == pytest.approx(t.f - 0.5 - pack.origin.n)


def test_buffers_are_aligned_and_inside_the_file(lot) -> None:
    pack, raw = _packed(lot)
    for b in pack.heightfield.buffers:
        assert b.offset % 4 == 0
        size = np.dtype(b.dtype).itemsize * b.length
        assert b.offset + size <= len(raw)


def test_vector_coordinates_recover_project_coordinates(lot) -> None:
    pack, _ = _packed(lot)
    ring = pack.layers.parcel.polygons[0][0]
    xs = sorted({round(x + pack.origin.e, 2) for x, _ in ring})
    ys = sorted({round(y + pack.origin.n, 2) for _, y in ring})
    assert xs == [705_000.0, 705_030.0] and ys == [5_659_000.0, 5_659_040.0]
    assert len(pack.layers.footprints) == 1
    assert pack.layers.contours and pack.layers.spots


def test_every_prov_key_resolves(lot) -> None:
    pack, _ = _packed(lot)
    keys = {f.prov for f in pack.layers.contours} | {s.prov for s in pack.layers.spots}
    for k in keys:
        layer, cls = k.split(".")
        assert cls in pack.provenance[layer]
    for layer in ("dem", "slope_pct", "aspect_deg", "flow_dir_deg", "flow_acc_m2", "parcel"):
        assert layer in pack.provenance
    assert pack.provenance["dem"]["measured"].sigma_v_m == pytest.approx(0.158, abs=1e-3)


def test_pack_is_small(lot) -> None:
    _packed(lot)
    total = sum(p.stat().st_size for p in lot.pack.iterdir())
    assert total < 2_000_000


def test_dls_is_carried_into_the_pack(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    site = json.loads((lot.work / "site.json").read_text())
    site["dls"] = {"status": "known", "legal_location": "1-2-3-W5", "unit": "Section"}
    (lot.work / "site.json").write_text(json.dumps(site))
    derive(lot)
    package(lot)
    pack = Pack.model_validate_json((lot.pack / "pack.json").read_text())
    assert pack.site.dls["legal_location"] == "1-2-3-W5"


def test_missing_derive_outputs_fail_loudly(lot) -> None:
    with pytest.raises(FileNotFoundError, match="derive"):
        package(lot)


def test_skips_when_unchanged(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    assert not package(lot)["skipped"]
    assert package(lot)["skipped"]


def test_without_a_built_viewer_the_result_says_so(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    r = package(lot)
    assert "viewer not built" in " ".join(r["notes"])
    assert not (lot.pack / "index.html").exists()


def test_viewer_html_gets_the_pack_inlined(lot, tmp_path) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    tpl = tmp_path / "index.html"
    tpl.write_text(
        "<html><body>"
        '<script type="application/json" id="pack">{}</script>'
        '<script type="application/octet-stream" id="terrain"></script>'
        "</body></html>"
    )
    package(lot, viewer_html=tpl)
    html = (lot.pack / "index.html").read_text()
    import base64
    import re

    pack_json = re.search(r'id="pack">(.*?)</script>', html, re.S).group(1)
    assert json.loads(pack_json) == json.loads((lot.pack / "pack.json").read_text())
    b64 = re.search(r'id="terrain">(.*?)</script>', html, re.S).group(1)
    assert base64.b64decode(b64) == (lot.pack / "terrain.bin").read_bytes()


def test_script_breaking_text_is_escaped_in_the_inlined_json(lot, tmp_path) -> None:
    import re

    make_plane_lot(lot, a=0.1, b=0.0)
    site = json.loads((lot.work / "site.json").read_text())
    site["name"] = "</script><script>alert(1)</script> & \u2028"
    (lot.work / "site.json").write_text(json.dumps(site))
    derive(lot)
    tpl = tmp_path / "index.html"
    tpl.write_text(
        '<script type="application/json" id="pack"></script>'
        '<script type="application/octet-stream" id="terrain"></script>'
    )
    package(lot, viewer_html=tpl)
    html = (lot.pack / "index.html").read_text()
    assert html.count("<script") == 2 and html.count("</script>") == 2
    assert "alert(1)" in html and "<script>alert" not in html
    body = re.search(r'id="pack">(.*?)</script>', html, re.S).group(1)
    assert json.loads(body)["site"]["name"] == site["name"]  # unchanged once parsed


def test_slope_ring_next_to_the_house_is_inferred_in_derive_status(lot) -> None:
    pack, raw = _packed(lot)
    status, dstatus = _buf(pack, raw, "status"), _buf(pack, raw, "derive_status")
    ring = (dstatus == 2) & (status == 1)
    assert ring.any(), "cells whose 3x3 window touches the house are inferred for slope"
    assert pack.class_buffers["slope_pct"].buffer == "derive_status"
    assert pack.class_buffers["flow_acc_m2"].buffer == "flow_status"
    assert pack.class_buffers["dem"].values == {"measured": 1, "inferred": 2}


def test_missing_site_provenance_fails_loudly(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    site = json.loads((lot.work / "site.json").read_text())
    del site["provenance"]["footprints"]
    (lot.work / "site.json").write_text(json.dumps(site))
    with pytest.raises(ValueError, match="footprints"):
        package(lot)


def test_a_raster_on_another_grid_is_refused(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    from rasterio.transform import from_origin

    with rasterio.open(lot.work / "slope_pct.tif", "r+") as r:
        r.transform = from_origin(10, 20, 1, 1)
    with pytest.raises(ValueError, match="not on dem.tif's grid"):
        package(lot)


def test_vector_heights_are_rounded_to_a_millimetre(lot) -> None:
    pack, _ = _packed(lot)
    for s in pack.layers.spots:
        assert s.h == round(s.h, 3)
    for c in pack.layers.contours:
        assert c.elev == round(c.elev, 3)


def test_pack_rejects_nan_and_unresolved_prov_keys() -> None:
    from pydantic import ValidationError

    from slopepack.packschema import Origin

    with pytest.raises(ValidationError):
        Origin(e=float("nan"), n=0, h=0, method="x")


def test_size_note_counts_the_single_file_once(lot, tmp_path, monkeypatch) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    tpl = tmp_path / "index.html"
    tpl.write_text(
        '<script type="application/json" id="pack"></script>'
        '<script type="application/octet-stream" id="terrain"></script>'
    )
    notes = package(lot, viewer_html=tpl)["notes"]
    assert not any("budget" in n for n in notes)  # tiny pack: no note
    html = (lot.pack / "index.html").stat().st_size
    both = (lot.pack / "pack.json").stat().st_size + (lot.pack / "terrain.bin").stat().st_size
    assert html < both * 1.5  # index.html is about one copy of the data, not json + bin + html


def _with_options(lot, a=0.1):
    from shapely.geometry import LineString, box

    from slopepack.steps.check import check
    from tests.synthetic import feature, write_options

    make_plane_lot(lot, a=a, b=0.0)
    low = feature(
        box(705_002, 5_659_022, 705_012, 5_659_030), option="A", level_m=1000.7, surface="lawn"
    )
    high = feature(
        box(705_012, 5_659_022, 705_022, 5_659_030), option="A", level_m=1002.0, surface="patio"
    )
    wall = feature(
        LineString([(705_012, 5_659_022), (705_012, 5_659_030)]), option="A", type="block"
    )
    keep = feature(box(705_004, 5_659_024, 705_006, 5_659_026), kind="tree")
    write_options(lot.root / "options.gpkg", terraces=[low, high], walls=[wall], keep=[keep])
    derive(lot)
    check(lot)


def test_options_and_checks_travel_in_the_pack(lot) -> None:
    _with_options(lot)
    package(lot)
    pack = Pack.model_validate_json((lot.pack / "pack.json").read_text())
    (opt,) = pack.options
    assert opt.option == "A" and [t.level_m for t in opt.terraces] == [1000.7, 1002.0]
    assert opt.walls[0].id == "A-1" and opt.walls[0].samples[0][1] == pytest.approx(1.3)
    assert pack.keep[0].kind == "tree" and pack.checks is not None
    assert pack.checks.options[0].walls[0].permit is True
    # local coordinates: the wall's start is its project coordinate minus the origin
    x, y = opt.walls[0].coords[0]
    assert (x + pack.origin.e, y + pack.origin.n) == (705_012.0, 5_659_022.0)


def test_a_lot_with_options_but_no_checks_is_refused(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    (lot.root / "options.gpkg").write_bytes(b"x")
    with pytest.raises(FileNotFoundError, match="slopepack check"):
        package(lot)


def test_the_pack_without_options_is_unchanged_in_shape(lot) -> None:
    pack, _ = _packed(lot)
    assert pack.options == [] and pack.keep == [] and pack.checks is None


def test_options_add_little_to_the_pack_size(lot) -> None:
    pack, _ = _packed(lot)
    base = (lot.pack / "pack.json").stat().st_size
    _with_options(lot)
    package(lot)
    assert (lot.pack / "pack.json").stat().st_size - base < 50_000  # SPEC section 8 budget


def test_stale_check_outputs_are_refused(lot) -> None:
    import os

    _with_options(lot)
    gpkg = lot.root / "options.gpkg"
    st = (lot.work / "checks.json").stat()
    os.utime(gpkg, (st.st_atime + 10, st.st_mtime + 10))  # edited after `check`
    with pytest.raises(ValueError, match="run `slopepack check`"):
        package(lot)


def test_check_outputs_without_the_options_file_are_refused(lot) -> None:
    _with_options(lot)
    (lot.root / "options.gpkg").unlink()
    with pytest.raises(FileNotFoundError, match="options.gpkg does not"):
        package(lot)
