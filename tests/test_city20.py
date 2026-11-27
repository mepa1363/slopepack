"""City of Calgary 20 cm DEM: import (dem --source city20), CGVD28 conversion in clip, derive."""

import json
import math
import os
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.crs import CRS
from rasterio.transform import from_origin
from shapely.geometry import shape

from slopepack import gdalcli, grids
from slopepack.geodesy import DatumMismatchError, cgvd28_to_cgvd2013, get_transformer
from slopepack.project import ProjectConfig
from slopepack.steps.clip import clip
from slopepack.steps.dem import DemSelectionError, dem
from slopepack.steps.derive import derive
from tests.conftest import PARCEL

HAVE_GRIDS = all((grids.cache_dir() / n).exists() for n in grids.PINNED_SHA256)
if not HAVE_GRIDS and os.environ.get("CI"):
    raise RuntimeError("CI must fetch the vertical grids")
needs_grids = pytest.mark.skipif(not HAVE_GRIDS, reason="run `python -m slopepack.grids fetch`")

# The synthetic lot sits where the real tile is, so the grids have coverage: shift the box
# into Calgary in EPSG:3776. Heights are CGVD28: z = 1000 + A*(X-X0) + B*(Y-Y0).
A, B = 0.30, 0.10
NAME = "DEM_LIDAR_2022-2024_20cm_S0000000"


def _bounds_3776() -> tuple[float, float, float, float]:
    t = get_transformer("EPSG:2955", "EPSG:3776")
    return t.transform_bounds(*PARCEL)


def _write_asc(folder: Path, hole: bool = False, epsg: int = 3776, margin: float = 20.0) -> Path:
    x0, y0, x1, y1 = _bounds_3776()
    west, north = math.floor(x0 - margin) + 0.1, math.ceil(y1 + margin) + 0.1  # off-grid corner
    width, height = int(x1 - x0 + 2 * margin) + 1, int(y1 - y0 + 2 * margin) + 1
    n, m = int(width / 0.2), int(height / 0.2)
    cols, rows = np.meshgrid(np.arange(n) + 0.5, np.arange(m) + 0.5)
    X, Y = west + cols * 0.2, north - rows * 0.2
    z = (1000.0 + A * (X - x0) + B * (Y - y0)).astype("float32")
    if hole:
        z[: m // 2, :] = -9999.0
    path = folder / f"{NAME}.asc"
    with rasterio.open(
        path, "w", driver="AAIGrid", width=n, height=m, count=1, dtype="float32",
        crs=CRS.from_epsg(epsg), transform=from_origin(west, north, 0.2, 0.2), nodata=-9999.0,
    ) as d:  # fmt: skip
        d.write(z, 1)
    if epsg == 3776:
        path.with_suffix(".prj").write_text(CITY_PRJ)  # the City's ESRI-style name, not GDAL's
    return path


CITY_PRJ = (
    'PROJCS["NAD_1983_3TM_114",GEOGCS["GCS_North_American_1983",DATUM["D_NORTH_AMERICAN_1983",'
    'SPHEROID["GRS_1980",6378137,298.257222101]],PRIMEM["Greenwich",0],'
    'UNIT["Degree",0.017453292519943295]],PROJECTION["Transverse_Mercator"],'
    'PARAMETER["scale_factor",0.9999],PARAMETER["central_meridian",-114],'
    'PARAMETER["latitude_of_origin",0],PARAMETER["false_easting",0],'
    'PARAMETER["false_northing",0],UNIT["Meter",1]]'
)  # the City's real .prj, as delivered


def _configure(lot, asc: Path, datum: str | None = "CGVD28") -> None:
    cfg = ProjectConfig.load(lot.project_yaml)
    cfg.dem.source = "city20"
    cfg.dem.file = str(asc)
    cfg.dem.vertical_datum = datum
    cfg.save(lot.project_yaml)


def test_import_writes_window_and_sources(lot, tmp_path: Path) -> None:
    asc = _write_asc(tmp_path)
    _configure(lot, asc)
    rep = dem(lot, None)
    sel = rep["selected"]
    assert sel["id"] == "CALGARY-DEM20-S0000000"
    assert (sel["resolution_m"], sel["epsg"], sel["acquired"]) == (0.2, 3776, "2022")
    assert rep["vertical_datum"] == "CGVD28"
    assert "user" in rep["vertical_datum_source"] and "ADR 0006" in rep["vertical_datum_source"]
    assert len(rep["source_sha256"]) == 64
    raw = lot.root / sel["raw_file"]
    assert raw.exists()
    with rasterio.open(raw) as r:
        assert r.crs.to_epsg() == 3776 and r.res == (0.2, 0.2)
        assert r.width * r.height < 400 * 400  # a window, not the whole tile


def test_datum_must_be_given_and_known(lot, tmp_path: Path) -> None:
    asc = _write_asc(tmp_path)
    _configure(lot, asc, datum=None)
    with pytest.raises(DatumMismatchError, match="--vertical-datum"):
        dem(lot, None)
    _configure(lot, asc, datum="MSL")
    with pytest.raises(DatumMismatchError):
        dem(lot, None)


def test_wrong_crs_is_refused(lot, tmp_path: Path) -> None:
    asc = _write_asc(tmp_path, epsg=2955)
    _configure(lot, asc)
    with pytest.raises(ValueError, match="EPSG:3776"):
        dem(lot, None)


def test_partial_coverage_is_refused(lot, tmp_path: Path) -> None:
    asc = _write_asc(tmp_path, hole=True)
    _configure(lot, asc)
    with pytest.raises(DemSelectionError, match="coverage"):
        dem(lot, None)


def test_missing_file_fails_loudly(lot, tmp_path: Path) -> None:
    _configure(lot, tmp_path / "nope.asc")
    with pytest.raises(FileNotFoundError):
        dem(lot, None)


def test_skips_when_unchanged(lot, tmp_path: Path) -> None:
    asc = _write_asc(tmp_path)
    _configure(lot, asc)
    first = dem(lot, None)
    assert dem(lot, None) == first


@needs_grids
def test_clip_converts_cgvd28_to_cgvd2013_exactly(lot, tmp_path: Path) -> None:
    asc = _write_asc(tmp_path)
    _configure(lot, asc)
    dem(lot, None)
    clip(lot)
    x0, y0, _, _ = _bounds_3776()
    t = get_transformer("EPSG:2955", "EPSG:3776")
    with rasterio.open(lot.work / "dem.tif") as d:
        z, tr = d.read(1).astype("float64"), d.transform
        assert d.res == (0.2, 0.2)
        rows, cols = np.nonzero(z != d.nodata)
        X, Y = t.transform(*(tr @ (cols + 0.5, rows + 0.5)))
        z28 = 1000.0 + A * (np.asarray(X) - x0) + B * (np.asarray(Y) - y0)
        want = cgvd28_to_cgvd2013(np.asarray(X), np.asarray(Y), z28)
        assert np.abs(z[rows, cols] - want).max() < 2e-3  # float32 plus bilinear on a plane
        # independent of the conversion function: at this synthetic lot (about 7 km east of
        # lot-001) CGVD2013 is 0.152 m above CGVD28; the shift varies a little across Calgary
        assert np.mean(z[rows, cols] - z28) == pytest.approx(0.1516, abs=0.002)
    sidecar = json.loads((lot.work / "dem.tif.provenance.json").read_text())["cells"]["measured"]
    assert sidecar["vdatum"] == "CGVD2013"
    assert "CGVD28" in sidecar["method"] and "CGG2013a" in sidecar["method"]
    assert sidecar["sigma_v_m"] == pytest.approx(math.hypot(0.026, 0.10))
    assert sidecar["sigma_random_m"] == pytest.approx(0.026)
    assert sidecar["sigma_from"] == "assumed"
    inferred = json.loads((lot.work / "dem.tif.provenance.json").read_text())["cells"]["inferred"]
    assert inferred["sigma_v_m"] == pytest.approx(math.hypot(0.20, 0.10))
    assert inferred["sigma_random_m"] == pytest.approx(0.20)  # local interpolation under roofs
    assert sidecar["sigma_h_m"] == 2.0


def test_clip_refuses_cgvd28_without_the_grids(lot, tmp_path: Path, monkeypatch) -> None:
    asc = _write_asc(tmp_path)
    _configure(lot, asc)
    dem(lot, None)
    monkeypatch.setenv("SLOPEPACK_PROJ_DIR", str(tmp_path / "empty"))
    with pytest.raises(grids.GridError):
        clip(lot)
    assert not (lot.work / "dem.tif").exists()


@needs_grids
@pytest.mark.skipif(
    not (gdalcli.shutil.which("gdal_contour") and gdalcli.shutil.which("ogr2ogr")), reason="no GDAL"
)
def test_derive_uses_random_noise_for_slope_and_total_sigma_for_contours(lot, tmp_path) -> None:
    asc = _write_asc(tmp_path)
    _configure(lot, asc)
    dem(lot, None)
    clip(lot)
    derive(lot)
    # slope is about 31.6 %: above 2.45 x the random-noise slope sigma (13.7 %), but far below
    # 2.45 x the slope sigma that the total vertical sigma would give (54 %)
    with rasterio.open(lot.work / "aspect_deg.tif") as a:
        z = a.read(1)
        assert (z != a.nodata).sum() > 1000
    feats = gdalcli.read_layer(lot.work / "terrain.gpkg", "contours")
    assert {
        f["properties"]["interval_m"] for f in feats if f["properties"]["status"] == "measured"
    } == {0.25}
    assert shape(feats[0]["geometry"]).length > 0


def test_provenance_accepts_a_random_sigma_and_rejects_bad_ones() -> None:
    from pydantic import ValidationError

    from slopepack.provenance import Provenance

    base = {
        "source": "s", "method": "m", "acquired": "2022", "status": "measured",
        "sigma_v_m": 0.1, "sigma_from": "assumed",
    }  # fmt: skip
    assert Provenance.model_validate({**base, "sigma_random_m": 0.03}).sigma_random_m == 0.03
    for bad in (0, -1, float("nan")):
        with pytest.raises(ValidationError):
            Provenance.model_validate({**base, "sigma_random_m": bad})


def test_the_citys_real_prj_is_recognised_as_epsg_3776() -> None:
    from pyproj import CRS

    from slopepack.sources.hrdem import horizontal_epsg

    class W:
        def to_wkt(self) -> str:
            return CRS.from_wkt(CITY_PRJ).to_wkt()

    assert horizontal_epsg(W()) == 3776


def test_a_file_that_is_not_a_city_tile_name_is_refused(lot, tmp_path: Path) -> None:
    asc = _write_asc(tmp_path)
    renamed = asc.rename(tmp_path / "12-smith-st.asc")
    renamed.with_suffix(".prj").write_text(CITY_PRJ)
    _configure(lot, renamed)
    with pytest.raises(ValueError, match="not a City tile name"):
        dem(lot, None)


def test_a_declared_datum_that_disagrees_with_the_stated_one_is_refused(
    lot, tmp_path: Path, monkeypatch
) -> None:
    import slopepack.steps.dem as dem_mod
    from slopepack.geodesy import VerticalDatum

    asc = _write_asc(tmp_path)
    _configure(lot, asc, datum="CGVD28")
    monkeypatch.setattr(dem_mod, "declared_vertical_datum", lambda crs: VerticalDatum.CGVD2013)
    with pytest.raises(DatumMismatchError, match="declares CGVD2013"):
        dem(lot, None)


def test_stating_cgvd2013_means_no_shift_and_a_smaller_sigma(lot, tmp_path: Path) -> None:
    asc = _write_asc(tmp_path)
    _configure(lot, asc, datum="CGVD2013")
    dem(lot, None)
    clip(lot)
    x0, y0, _, _ = _bounds_3776()
    t = get_transformer("EPSG:2955", "EPSG:3776")
    with rasterio.open(lot.work / "dem.tif") as d:
        z, tr = d.read(1).astype("float64"), d.transform
        rows, cols = np.nonzero(z != d.nodata)
        X, Y = t.transform(*(tr @ (cols + 0.5, rows + 0.5)))
        z_in = 1000.0 + A * (np.asarray(X) - x0) + B * (np.asarray(Y) - y0)
        assert np.abs(z[rows, cols] - z_in).max() < 2e-3
    m = json.loads((lot.work / "dem.tif.provenance.json").read_text())["cells"]["measured"]
    assert m["sigma_v_m"] == pytest.approx(0.026) and "converted" not in m["method"]


@needs_grids
def test_switching_the_stated_datum_reruns_dem_and_clip(lot, tmp_path: Path) -> None:
    asc = _write_asc(tmp_path)
    _configure(lot, asc, datum="CGVD2013")
    dem(lot, None)
    clip(lot)
    with rasterio.open(lot.work / "dem.tif") as d:
        before = d.read(1).astype("float64")
        nd = d.nodata
    _configure(lot, asc, datum="CGVD28")
    dem(lot, None)
    clip(lot)
    with rasterio.open(lot.work / "dem.tif") as d:
        after = d.read(1).astype("float64")
    ok = (before != nd) & (after != nd)
    assert np.mean(after[ok] - before[ok]) == pytest.approx(0.1516, abs=0.002)


def test_cli_saves_the_absolute_file_path_and_refuses_it_for_hrdem(lot, tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from slopepack.cli import app

    asc = _write_asc(tmp_path)
    r = CliRunner().invoke(app, ["dem", "--lot", str(lot.root), "--file", str(asc)])
    assert r.exit_code == 1 and "only apply to --source city20" in r.output
    r = CliRunner().invoke(
        app,
        ["dem", "--lot", str(lot.root), "--source", "city20", "--file", str(asc),
         "--vertical-datum", "CGVD28", "--check"],
    )  # fmt: skip
    assert r.exit_code == 0, r.output
    cfg = ProjectConfig.load(lot.project_yaml)
    assert cfg.dem.file == str(asc.resolve()) and cfg.dem.vertical_datum == "CGVD28"
    # the path stays in project.yaml; only the file name goes into dem_sources.json
    CliRunner().invoke(app, ["dem", "--lot", str(lot.root)])
    sources = (lot.work / "dem_sources.json").read_text()
    assert str(tmp_path) not in sources and asc.name in sources
