import json
import math

import numpy as np
import pytest
import rasterio
from pyproj import Transformer
from rasterio.transform import from_origin
from shapely.geometry import Point, box, shape

from slopepack.geodesy import DatumMismatchError
from slopepack.project import LotPaths
from slopepack.provenance import read_raster_sidecar
from slopepack.steps.clip import INFERRED, MEASURED, NODATA, clip
from tests.conftest import FOOTPRINT, PARCEL, RAMP_BASE, RAMP_DX, RAMP_DY, make_ramp_cog

ITEM = "NRCAN-Test_utm11_2020-1m"


def _sources(lot: LotPaths, datum: str = "CGVD2013", epsg: int = 3979) -> None:
    rel = f"raw/dem/{ITEM}-dtm.tif"
    doc = {
        "vertical_datum": datum,
        "selected": {
            "id": ITEM,
            "acquired": "2020-10-08",
            "resolution_m": 1.0,
            "epsg": epsg,
            "raw_file": rel,
        },
    }
    (lot.work / "dem_sources.json").write_text(json.dumps(doc))


def _raw_2955(lot: LotPaths, hole: bool = False) -> None:
    """Source raster already in EPSG:2955 on the integer metre grid: z = f(col, row) exactly."""
    x0, y0 = 704_900, 5_659_150  # west, north (integers)
    w, h = 250, 250
    cols, rows = np.meshgrid(np.arange(w), np.arange(h))
    z = (1000 + 0.5 * cols + 0.25 * rows).astype("float32")
    if hole:
        z[120:124, 105:109] = NODATA  # x 705005-705008, y 5659026-5659030: inside the parcel
    p = lot.raw / "dem" / f"{ITEM}-dtm.tif"
    p.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        p, "w", driver="GTiff", width=w, height=h, count=1, dtype="float32",
        crs="EPSG:2955", transform=from_origin(x0, y0, 1, 1), nodata=NODATA,
    ) as d:  # fmt: skip
        d.write(z, 1)
    _sources(lot, epsg=2955)


def _expected_cells(lot_buffer: float = 5.0):
    area = box(*PARCEL).buffer(lot_buffer)
    x0, y0, x1, y1 = (math.floor(area.bounds[0]), math.floor(area.bounds[1]),
                      math.ceil(area.bounds[2]), math.ceil(area.bounds[3]))  # fmt: skip
    return area, (x0, y0, x1, y1)


def test_identity_clip_is_exact(lot: LotPaths) -> None:
    _raw_2955(lot)
    clip(lot)
    area, (x0, y0, x1, y1) = _expected_cells()
    with rasterio.open(lot.work / "dem.tif") as d, rasterio.open(lot.work / "dem_mask.tif") as m:
        assert d.crs.to_epsg() == 2955
        assert d.nodata == NODATA
        assert (d.bounds.left, d.bounds.bottom, d.bounds.right, d.bounds.top) == (x0, y0, x1, y1)
        z, mask = d.read(1), m.read(1)
        for row in range(d.height):
            for col in range(d.width):
                cx, cy = d.xy(row, col)
                inside = area.contains(Point(cx, cy))
                if inside:
                    src_col, src_row = int(cx - 704_900), int(5_659_150 - cy)
                    assert z[row, col] == np.float32(1000 + 0.5 * src_col + 0.25 * src_row)
                    assert mask[row, col] in (MEASURED, INFERRED)
                else:
                    assert z[row, col] == NODATA
                    assert mask[row, col] == 0


def test_footprint_cells_are_inferred_with_a_one_pixel_margin(lot: LotPaths) -> None:
    _raw_2955(lot)
    clip(lot)
    fp = box(*FOOTPRINT)
    with rasterio.open(lot.work / "dem_mask.tif") as m:
        mask = m.read(1)
        for row in range(m.height):
            for col in range(m.width):
                cx, cy = m.xy(row, col)
                p = Point(cx, cy)
                if fp.buffer(1.0).contains(p):
                    assert mask[row, col] == INFERRED
                elif not fp.buffer(2.5).contains(p) and mask[row, col] != 0:
                    assert mask[row, col] == MEASURED


def test_reprojects_from_3979_with_bilinear(lot: LotPaths) -> None:
    (lot.raw / "dem").mkdir(parents=True, exist_ok=True)
    west, north = make_ramp_cog(lot.raw / "dem" / f"{ITEM}-dtm.tif")
    _sources(lot)
    clip(lot)
    t = Transformer.from_crs("EPSG:2955", "EPSG:3979", always_xy=True)
    with rasterio.open(lot.work / "dem.tif") as d:
        z = d.read(1)
        checked = 0
        for row in range(0, d.height, 7):
            for col in range(0, d.width, 7):
                if z[row, col] == NODATA:
                    continue
                x, y = t.transform(*d.xy(row, col))
                # ramp is affine in 3979 pixel space, so bilinear is exact there
                expect = RAMP_BASE + RAMP_DX * (x - west - 0.5) + RAMP_DY * (north - y - 0.5)
                assert z[row, col] == pytest.approx(expect, abs=1e-3)
                checked += 1
        assert checked > 20


def test_provenance_sidecar(lot: LotPaths) -> None:
    _raw_2955(lot)
    clip(lot)
    prov = read_raster_sidecar(lot.work / "dem.tif")
    m, i = prov.cells["measured"], prov.cells["inferred"]
    assert m.project == ITEM and m.acquired == "2020-10-08"
    assert m.status.value == "measured" and i.status.value == "inferred"
    assert m.sigma_v_m == pytest.approx(math.hypot(0.15, 0.05))
    assert m.sigma_from == "assumed" and m.vdatum == "CGVD2013" and m.crs == "EPSG:2955"
    assert i.sigma_v_m is not None and i.sigma_v_m > m.sigma_v_m
    assert prov.mask_file == "dem_mask.tif"


@pytest.mark.parametrize("datum", ["CGVD28", "MSL", ""])
def test_datum_mismatch_fails_loudly_and_writes_nothing(lot: LotPaths, datum: str) -> None:
    _raw_2955(lot)
    _sources(lot, datum=datum, epsg=2955)
    with pytest.raises(DatumMismatchError):
        clip(lot)
    assert not (lot.work / "dem.tif").exists()


def test_project_datum_vs_source_datum_mixed_refused(lot: LotPaths) -> None:
    _raw_2955(lot)
    doc = json.loads((lot.work / "dem_sources.json").read_text())
    doc["vertical_datum"] = "CGVD28"
    (lot.work / "dem_sources.json").write_text(json.dumps(doc))
    with pytest.raises(DatumMismatchError, match="CGVD28"):
        clip(lot)


def test_gap_inside_clip_area_refused(lot: LotPaths) -> None:
    _raw_2955(lot, hole=True)
    with pytest.raises(ValueError, match="missing"):
        clip(lot)
    assert not (lot.work / "dem.tif").exists()


def test_missing_inputs_fail_loudly(lot: LotPaths) -> None:
    with pytest.raises(FileNotFoundError, match="dem"):
        clip(lot)


def test_skips_when_unchanged_and_reruns_on_input_change(lot: LotPaths) -> None:
    _raw_2955(lot)
    clip(lot)
    mtime = (lot.work / "dem.tif").stat().st_mtime_ns
    clip(lot)
    assert (lot.work / "dem.tif").stat().st_mtime_ns == mtime
    site = json.loads((lot.work / "site.json").read_text())
    site["footprints"] = []
    (lot.work / "site.json").write_text(json.dumps(site))
    clip(lot)
    assert (lot.work / "dem.tif").stat().st_mtime_ns != mtime
    with rasterio.open(lot.work / "dem_mask.tif") as m:
        assert INFERRED not in m.read(1)


def test_parcel_polygon_unused_geometry_check(lot: LotPaths) -> None:
    # sanity: the conftest parcel really is the 30 x 40 box the expectations above assume
    site = json.loads((lot.work / "site.json").read_text())
    assert shape(site["parcel"]["geometry"]).bounds == PARCEL


def test_failed_clip_removes_previous_outputs(lot: LotPaths) -> None:
    _raw_2955(lot)
    clip(lot)
    assert (lot.work / "dem.tif").exists()
    _sources(lot, datum="CGVD28", epsg=2955)
    with pytest.raises(DatumMismatchError):
        clip(lot)
    for name in ("dem.tif", "dem_mask.tif", "dem.tif.provenance.json"):
        assert not (lot.work / name).exists()


def test_raw_file_declaring_another_vertical_datum_refused(lot: LotPaths) -> None:
    _raw_2955(lot)
    raw = lot.raw / "dem" / f"{ITEM}-dtm.tif"
    with rasterio.open(raw, "r+") as d:
        d.crs = rasterio.crs.CRS.from_string("EPSG:2955+5713")  # CGVD28
    with pytest.raises(DatumMismatchError, match="CGVD28"):
        clip(lot)


def test_raw_crs_must_match_dem_sources(lot: LotPaths) -> None:
    _raw_2955(lot)
    _sources(lot, epsg=3979)  # file is really 2955
    with pytest.raises(ValueError, match="dem_sources.json says"):
        clip(lot)


def test_larger_buffer_than_downloaded_says_rerun_dem(lot: LotPaths) -> None:
    from slopepack.project import ProjectConfig

    _raw_2955(lot)
    cfg = ProjectConfig.load(lot.project_yaml)
    cfg.dem.buffer_m = 300.0
    cfg.save(lot.project_yaml)
    with pytest.raises(ValueError, match="rerun `slopepack dem`"):
        clip(lot)


def test_invalid_buffer_assignment_rejected() -> None:
    from pydantic import ValidationError

    from slopepack.project import ProjectConfig

    cfg = ProjectConfig(name="x", address="y")
    with pytest.raises(ValidationError):
        cfg.dem.buffer_m = -5.0
    assert cfg.dem.buffer_m == 5.0
