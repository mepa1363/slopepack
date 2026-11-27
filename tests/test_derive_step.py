import math
import os

import pytest
import rasterio
from shapely.geometry import Point, box, shape

from slopepack import gdalcli
from slopepack.provenance import read_layer_provenance, read_raster_sidecar
from slopepack.steps.derive import derive
from tests.conftest import FOOTPRINT, PARCEL, make_plane_lot

_HAVE_GDAL = bool(gdalcli.shutil.which("gdal_contour") and gdalcli.shutil.which("ogr2ogr"))
if not _HAVE_GDAL and os.environ.get("CI"):
    raise RuntimeError("CI must install gdal-bin: derive tests cannot be skipped there")
pytestmark = pytest.mark.skipif(not _HAVE_GDAL, reason="GDAL command-line tools not installed")


def _contours(lot):
    return gdalcli.read_layer(lot.work / "terrain.gpkg", "contours")


def test_contours_are_where_the_plane_says(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)  # z = 1000 + 0.1 * (x - 705000)
    derive(lot)
    feats = _contours(lot)
    assert feats, "no contours"
    for f in feats:
        p = f["properties"]
        x_expected = 705_000 + (p["elev"] - 1000) / 0.1
        for x, _y in shape(f["geometry"]).coords:
            assert x == pytest.approx(x_expected, abs=1e-3)  # float32 heights
        assert p["elev"] / p["interval_m"] == pytest.approx(round(p["elev"] / p["interval_m"]))
        assert p["interval_m"] == (1.0 if p["status"] == "inferred" else 0.5)
        if p["status"] == "inferred":  # only inside the house's one-pixel band
            assert 705_008 <= x_expected <= 705_022


def test_only_one_metre_levels_cross_the_house(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    feats = _contours(lot)
    levels = {(f["properties"]["elev"], f["properties"]["status"]) for f in feats}
    assert (1001.0, "inferred") in levels  # x = 705010, inside the house's band
    assert (1002.0, "inferred") in levels  # x = 705020
    assert (1000.5, "measured") in levels  # x = 705005, in the open
    # the 0.5 m level x = 705015 is drawn in the open but never across the house
    band = box(FOOTPRINT[0] - 1, FOOTPRINT[1] - 1, FOOTPRINT[2] + 1, FOOTPRINT[3] + 1)
    assert (1001.5, "measured") in levels
    for f in feats:
        if f["properties"]["status"] == "measured":
            assert shape(f["geometry"]).intersection(band).length < 1e-6


def test_index_contours_every_fifth_interval(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    for f in _contours(lot):
        p = f["properties"]
        assert bool(p["index"]) == (round(p["elev"] / p["interval_m"]) % 5 == 0)


def test_layer_is_in_epsg_2955(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    assert gdalcli.layer_srs_epsg(lot.work / "terrain.gpkg", "contours") == 2955


def test_slope_and_aspect_rasters(lot) -> None:
    make_plane_lot(lot, a=0.03, b=0.04)  # 5 % slope, downslope toward 216.87 degrees
    derive(lot)
    with rasterio.open(lot.work / "slope_pct.tif") as s:
        row, col = s.index(705_005.5, 5_659_005.5)  # in the open, clear of the house
        assert s.read(1)[row, col] == pytest.approx(5.0, abs=1e-3)
    prov = read_raster_sidecar(lot.work / "slope_pct.tif")
    assert prov.cells["measured"].quantity == "slope_pct"
    assert prov.cells["measured"].sigma == pytest.approx(100 * math.sqrt(12) / 8 * 0.158113883)


def test_aspect_is_nodata_when_slope_is_inside_its_noise(lot) -> None:
    make_plane_lot(lot, a=0.03, b=0.04)  # 5 % is below the 6.8 % slope noise at sigma 0.158 m
    derive(lot)
    with rasterio.open(lot.work / "aspect_deg.tif") as a:
        z = a.read(1)
        assert (z == a.nodata).all()


def test_aspect_threshold_is_2_45_sigma(lot) -> None:
    # slope 15 % > 6.84 but < 2.45 * 6.84 = 16.8 %: still nodata; 20 % is valid
    make_plane_lot(lot, a=0.15, b=0.0)
    derive(lot)
    with rasterio.open(lot.work / "aspect_deg.tif") as a:
        row, col = a.index(705_005.5, 5_659_005.5)
        assert a.read(1)[row, col] == a.nodata
    make_plane_lot(lot, a=0.2, b=0.0)
    derive(lot)
    with rasterio.open(lot.work / "aspect_deg.tif") as a:
        assert a.read(1)[row, col] == pytest.approx(270.0, abs=1e-3)


def test_aspect_provenance_does_not_claim_a_degree_sigma(lot) -> None:
    make_plane_lot(lot, a=0.3, b=0.0)
    derive(lot)
    prov = read_raster_sidecar(lot.work / "aspect_deg.tif").cells["measured"]
    assert prov.quantity == "slope_pct"
    assert "nodata below" in prov.method


def test_contour_provenance_follows_the_source_sigma_from(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    prov = read_layer_provenance(lot.work / "terrain.provenance.json")
    assert prov["contours"]["measured"].sigma_from == "assumed"  # inherited from dem.tif


def test_steep_plane_has_a_valid_aspect(lot) -> None:
    make_plane_lot(lot, a=0.3, b=0.0)  # 30 %, downslope toward 270
    derive(lot)
    with rasterio.open(lot.work / "aspect_deg.tif") as a:
        row, col = a.index(705_005.5, 5_659_005.5)
        assert a.read(1)[row, col] == pytest.approx(270.0, abs=1e-3)


def test_spots_parcel_corners_match_the_plane(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    spots = gdalcli.read_layer(lot.work / "terrain.gpkg", "spots")
    corners = [s for s in spots if s["properties"]["kind"] == "parcel_corner"]
    assert len(corners) == 4
    for s in corners:
        x, y = s["geometry"]["coordinates"]
        assert s["properties"]["z"] == pytest.approx(1000 + 0.1 * (x - 705_000), abs=1e-4)
        assert s["properties"]["status"] == "measured"
        # horizontal error 2 m on a 0.1 slope adds 0.2 m to 0.158 m in quadrature
        assert s["properties"]["sigma_v_m"] == pytest.approx(math.hypot(0.158113883, 0.2), abs=1e-3)


def test_house_corners_are_inferred_and_high_low_are_exact(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    spots = gdalcli.read_layer(lot.work / "terrain.gpkg", "spots")
    house = [s for s in spots if s["properties"]["kind"] == "house_corner"]
    assert len(house) == 4
    assert all(s["properties"]["status"] == "inferred" for s in house)
    assert all(
        s["properties"]["sigma_v_m"] == pytest.approx(math.hypot(0.5, 0.2), abs=1e-3) for s in house
    )
    high = next(s for s in spots if s["properties"]["kind"] == "high")
    low = next(s for s in spots if s["properties"]["kind"] == "low")
    # highest measured cell centre inside the parcel is the easternmost column; ties -> first row
    assert high["geometry"]["coordinates"][0] == pytest.approx(705_029.5)
    assert low["geometry"]["coordinates"][0] == pytest.approx(705_000.5)
    assert shape(high["geometry"]).within(box(*PARCEL)) and Point(
        low["geometry"]["coordinates"]
    ).within(box(*PARCEL))
    assert high["properties"]["z"] == pytest.approx(1002.95, abs=1e-4)


def test_provenance_for_every_derived_layer(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    prov = read_layer_provenance(lot.work / "terrain.provenance.json")
    assert set(prov) == {"contours", "spots"}
    for layer in prov.values():
        assert layer["measured"].status.value == "measured"
        assert layer["inferred"].status.value == "inferred"
        assert layer["inferred"].sigma_v_m > layer["measured"].sigma_v_m
    assert "0.5 m" in prov["contours"]["measured"].method
    assert "1 m" in prov["contours"]["inferred"].method
    for f in _contours(lot):
        assert f["properties"]["prov"] == f"contours.{f['properties']['status']}"


def test_interval_override_must_respect_the_sigma_rule(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    with pytest.raises(ValueError, match="2 x sigma"):
        derive(lot, interval=0.25)  # inferred cells have sigma 0.5 m, so need >= 1.0 m
    derive(lot, interval=1.0)
    assert {f["properties"]["interval_m"] for f in _contours(lot)} == {1.0}


def test_skips_when_unchanged_and_reruns_on_new_interval(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    first = derive(lot)
    assert not first["skipped"]
    assert derive(lot)["skipped"]
    assert not derive(lot, interval=1.0)["skipped"]


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf"), 0.1])
def test_bad_interval_is_refused_and_keeps_the_good_outputs(lot, bad: float) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)
    with pytest.raises(ValueError):
        derive(lot, interval=bad)
    assert (lot.work / "terrain.gpkg").exists() and (lot.work / "slope_pct.tif").exists()


def test_failure_after_validation_removes_old_outputs(lot, monkeypatch) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    derive(lot)

    def boom(*a, **k):
        raise gdalcli.GdalError("boom")

    monkeypatch.setattr(gdalcli, "contour", boom)
    with pytest.raises(gdalcli.GdalError):
        derive(lot, interval=1.0)
    assert not (lot.work / "terrain.gpkg").exists()
    assert not (lot.work / "slope_pct.tif").exists()


def test_cli_derive(lot) -> None:
    from typer.testing import CliRunner

    from slopepack.cli import app

    make_plane_lot(lot, a=0.1, b=0.0)
    r = CliRunner().invoke(app, ["derive", "--lot", str(lot.root)])
    assert r.exit_code == 0 and "terrain: work/terrain.gpkg" in r.output
    r = CliRunner().invoke(app, ["derive", "--lot", str(lot.root), "--interval", "0.1"])
    assert r.exit_code == 1 and "derive failed" in r.output


def test_missing_dem_fails_loudly(lot) -> None:
    with pytest.raises(FileNotFoundError, match="clip"):
        derive(lot)
