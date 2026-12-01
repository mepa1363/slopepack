"""ground_qa: the federal DTM against the accepted City ground, on bare ground only (ADR 0028).

The City ground is a real 20 cm source run through the real clip (CGVD28 converted to CGVD2013).
The federal pair is synthetic with an exact answer: the DTM is the converted ground plus a known
offset plus seeded noise. The house, its surroundings and a tree carry a deliberate bias in the
DTM, so a step that does not exclude them cannot recover the offset.
"""

import json
import re
import shutil
from pathlib import Path

import numpy as np
import pytest
import rasterio
import shapely
from rasterio.transform import from_origin
from scipy.ndimage import map_coordinates
from shapely.geometry import box
from typer.testing import CliRunner

from slopepack.cli import app
from slopepack.geodesy import get_transformer
from slopepack.project import Lock
from slopepack.sources.hrdem import HrdemItem
from slopepack.steps import ground_qa as gq
from slopepack.steps.clip import clip
from slopepack.steps.ground_qa import GroundAccuracy, ground_qa
from slopepack.steps.surfaces import acquire_surfaces
from tests.conftest import FOOTPRINT, NODATA, PARCEL, make_plane_lot
from tests.surface_pair import Catalogue
from tests.test_city20 import needs_grids

pytestmark = needs_grids  # the real clip converts CGVD28 with NRCan's grids

OFFSET = 0.20  # federal DTM minus City ground, built in
NOISE = 0.03  # seeded N(0, NOISE) on the federal DTM
SEED = 20261201
ROOF_M, TREE_PEAK_M, TREE_RADIUS_M = 6.0, 8.0, 4.0
TREE = (705_025.0, 5_659_030.0)
DTM_URL, DSM_URL = "https://example.org/gq-dtm.tif", "https://example.org/gq-dsm.tif"


def _city_lot(lot, datum: str = "CGVD28") -> None:
    """A 20 cm City ground: plane z = 1000 + 0.05 dx - 0.10 dy in the City's datum, then clip."""
    item = "CALGARY-DEM20-S0000000"
    x0, y0, w, h = 704_900.0, 5_659_150.0, 1250, 1250  # 250 m at 0.2 m
    cols, rows = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
    dx, dy = x0 + cols * 0.2 - 705_000, y0 - rows * 0.2 - 5_659_000
    raw = lot.raw / "dem" / f"{item}-dtm.tif"
    raw.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        raw, "w", driver="GTiff", width=w, height=h, count=1, dtype="float32",
        crs="EPSG:2955", transform=from_origin(x0, y0, 0.2, 0.2), nodata=NODATA,
    ) as out:  # fmt: skip
        out.write((1000.0 + 0.05 * dx - 0.10 * dy).astype("float32"), 1)
    (lot.work / "dem_sources.json").write_text(
        json.dumps(
            {
                "kind": "city20",
                "collection": "City of Calgary DEM 20 cm",
                "licence": "City terms",
                "vertical_datum": datum,
                "selected": {
                    "id": item,
                    "acquired": "2022",
                    "resolution_m": 0.2,
                    "epsg": 2955,
                    "raw_file": f"raw/dem/{item}-dtm.tif",
                },
            }
        )
    )
    clip(lot)


def _ground(lot) -> tuple[np.ndarray, np.ndarray, rasterio.Affine]:
    with rasterio.open(lot.work / "dem.tif") as dem, rasterio.open(lot.work / "dem_mask.tif") as m:
        return dem.read(1).astype("float64"), m.read(1), dem.transform


def _centres(shape, transform):
    rows, cols = np.indices(shape)
    return transform @ ((cols + 0.5), (rows + 0.5))


def _write_pair(folder: Path, lot, epsg: int, offset: float, seed: int = SEED):
    """The federal pair on a 1 m native grid in ``epsg``, and the oracle for what is bare."""
    ground, _, g_tf = _ground(lot)
    valid = ground != NODATA
    to_native = get_transformer("EPSG:2955", f"EPSG:{epsg}")
    left, bottom = g_tf.c - 20, g_tf.f + g_tf.e * ground.shape[0] - 20
    right, top = g_tf.c + g_tf.a * ground.shape[1] + 20, g_tf.f + 20
    x0, y0, x1, y1 = to_native.transform_bounds(left, bottom, right, top)
    west, north = float(int(x0)), float(int(y1) + 1)
    width, height = int(x1 - x0) + 2, int(y1 - y0) + 2
    cols, rows = np.meshgrid(np.arange(width) + 0.5, np.arange(height) + 0.5)
    xs, ys = get_transformer(f"EPSG:{epsg}", "EPSG:2955").transform(west + cols, north - rows)
    # The ground at each native cell centre: bilinear sample of the clipped ground.
    fc, fr = (~g_tf) @ (xs, ys)
    filled = np.where(valid, ground, 1000.0)
    clean = map_coordinates(filled, [fr - 0.5, fc - 0.5], order=1, mode="nearest") + offset
    dtm = clean + np.random.default_rng(seed).normal(0.0, NOISE, clean.shape)
    house = shapely.contains_xy(box(*FOOTPRINT), xs, ys)
    near_house = shapely.contains_xy(box(*FOOTPRINT).buffer(1.5), xs, ys)
    cone = np.clip(
        TREE_PEAK_M * (1 - np.hypot(xs - TREE[0], ys - TREE[1]) / TREE_RADIUS_M), 0, None
    )
    dtm = dtm + 1.0 * house + 0.5 * (near_house & ~house) + 0.4 * (cone > 1.0)
    dsm = np.where(house, dtm + ROOF_M, np.where(near_house, dtm, dtm + cone - 0.4 * (cone > 1.0)))
    paths = []
    for name, data in (("dtm", dtm), ("dsm", dsm)):
        path = folder / f"gq-{name}-{epsg}.tif"
        with rasterio.open(
            path, "w", driver="GTiff", width=width, height=height, count=1, dtype="float32",
            crs=f"EPSG:{epsg}", transform=from_origin(west, north, 1, 1), nodata=NODATA,
        ) as out:  # fmt: skip
            out.write(data.astype("float32"), 1)
        paths.append(path)
    return paths, (xs, ys, dtm, dsm)


def _oracle(lot, epsg: int, native) -> tuple[int, float, float]:
    """Bare cells, offset and spread by the stated rules, by explicit loops over the 1 m cells.

    The offset is the median of (federal DTM minus the mean of the cell's 25 ground cells) and
    the spread is 1.4826 x MAD; both are rounded to 1 mm as the step reports them.
    """
    assert epsg == 2955
    xs, ys, dtm, dsm = native
    dtm, dsm = dtm.astype("float32").astype("float64"), dsm.astype("float32").astype("float64")
    ground, mask, g_tf = _ground(lot)
    gx, gy = _centres(ground.shape, g_tf)
    near = shapely.contains_xy(box(*FOOTPRINT).buffer(gq.FOOTPRINT_EXCLUDE_MARGIN_M), gx, gy)
    good = (ground != NODATA) & (mask == 1) & ~near
    diffs = []
    for r in range(xs.shape[0]):
        for c in range(xs.shape[1]):
            if dsm[r, c] - dtm[r, c] > gq.DSM_MINUS_DTM_MAX_M:
                continue
            x, y = xs[r, c], ys[r, c]
            sel = (gx > x - 0.5) & (gx < x + 0.5) & (gy > y - 0.5) & (gy < y + 0.5)
            if sel.sum() == 25 and good[sel].all():
                diffs.append(dtm[r, c] - ground[sel].mean())
    diffs = np.array(diffs)
    offset = float(np.median(diffs))
    spread = 1.4826 * float(np.median(np.abs(diffs - offset)))
    return len(diffs), round(offset, 3), round(spread, 3)


@pytest.fixture
def served(lot, tmp_path, monkeypatch):
    """A City 20 cm lot plus a way to take a federal bundle for it with no network."""
    _city_lot(lot)
    real_open = rasterio.open

    def offline_only(fp, *args, **kwargs):
        if isinstance(fp, str) and fp.startswith(("http://", "https://", "/vsicurl")):
            raise AssertionError(f"a test tried to read the network: {fp}")
        return real_open(fp, *args, **kwargs)

    monkeypatch.setattr(rasterio, "open", offline_only)

    def serve(name: str = "bundle", epsg: int = 2955, offset: float = OFFSET) -> tuple[Path, tuple]:
        (dtm, dsm), native = _write_pair(tmp_path, lot, epsg, offset)
        files = {DTM_URL: dtm, DSM_URL: dsm}

        def download(href, bounds, dest, *, epsg):
            from slopepack.sources.hrdem import download_window

            return download_window(str(files[href]), bounds, dest, epsg=epsg)

        monkeypatch.setattr("slopepack.steps.surfaces.download_window", download)
        monkeypatch.setattr("slopepack.steps.surfaces.coverage_fraction", lambda *a, **k: 1.0)
        item = HrdemItem("NRCAN-Pair_utm11_2020-1m", "2020-10-08", 1.0, epsg, DTM_URL, DSM_URL)
        out = tmp_path / name
        acquire_surfaces(lot, Catalogue([item]), out)
        return out, native

    return lot, serve


def test_the_median_recovers_the_offset_and_n_is_the_exact_bare_count(served) -> None:
    lot, serve = served
    bundle, native = serve()
    run = ground_qa(lot, bundle)
    result = run.result
    expected, oracle_offset, oracle_spread = _oracle(lot, 2955, native)
    assert not run.skipped
    assert result.status == "measured" and result.reason is None
    assert result.n_cells == expected and expected > 300
    assert result.offset_m == pytest.approx(oracle_offset, abs=1e-9)
    assert result.spread_m == pytest.approx(oracle_spread, abs=1e-9)
    assert result.offset_m == pytest.approx(OFFSET, abs=0.005)  # the built-in offset
    assert 0.024 < result.spread_m < 0.036  # robust sigma of N(0, 0.03) noise
    # The excluded zones carry a 0.4 to 1.0 m bias; with them the median would still be near
    # 0.20 m, but the count and the spread would not match the oracle, which the asserts above pin.
    assert result.provenance is not None
    prov = result.provenance
    assert prov.status == "measured" and prov.vdatum == "CGVD2013"
    assert prov.sigma_v_m is None and "not derived" in prov.sigma_v_note
    assert "sigma_v_m" in saved_provenance(lot) and saved_provenance(lot)["sigma_v_m"] is None
    assert "median" in prov.method and "CGVD28" in prov.method
    assert prov.federal_acquired == "2020-10-08" and prov.ground_acquired == "2022"
    saved = json.loads((lot.work / gq.OUTPUT).read_text())
    assert saved["n_cells"] == expected and saved["status"] == "measured"
    assert gq.STEP in Lock(lot.lock).steps


def saved_provenance(lot) -> dict:
    return json.loads((lot.work / gq.OUTPUT).read_text())["provenance"]


def test_the_ground_is_read_converted_once(served) -> None:
    # The City raw heights are CGVD28; the clip adds about +0.16 m. The step reads the converted
    # ground, so the built-in 0.20 m is the whole difference. Reading the raw CGVD28 heights would
    # give about 0.36 m, and converting them twice about 0.04 m.
    lot, serve = served
    bundle, _ = serve()
    assert abs(ground_qa(lot, bundle).result.offset_m - OFFSET) < 0.01  # not 0.36 or 0.04


def test_unchanged_inputs_are_skipped_and_changed_inputs_rerun(served, tmp_path) -> None:
    lot, serve = served
    bundle, _ = serve()
    first = ground_qa(lot, bundle)
    out = lot.work / gq.OUTPUT
    stamp = out.stat().st_mtime_ns
    second = ground_qa(lot, bundle)
    assert second.skipped and second.result == first.result
    assert out.stat().st_mtime_ns == stamp
    other, _ = serve("bundle2", offset=0.30)
    third = ground_qa(lot, other)
    assert not third.skipped
    assert third.result.offset_m == pytest.approx(0.30, abs=0.005)


def test_a_constant_change_reruns_the_step(served, monkeypatch) -> None:
    lot, serve = served
    bundle, _ = serve()
    first = ground_qa(lot, bundle)
    monkeypatch.setattr(gq, "DSM_MINUS_DTM_MAX_M", 0.20)
    again = ground_qa(lot, bundle)
    assert not again.skipped and again.result.n_cells <= first.result.n_cells


def test_a_native_grid_in_another_crs_still_recovers_the_offset(served) -> None:
    lot, serve = served
    aligned, _ = serve("a", epsg=2955)
    reference = ground_qa(lot, aligned).result
    other, _ = serve("b", epsg=3979)
    result = ground_qa(lot, other).result
    assert result.status == "measured"
    assert result.offset_m == pytest.approx(OFFSET, abs=0.02)  # centroid of 20 cm cells vs centre
    assert 0.8 * reference.n_cells < result.n_cells < 1.2 * reference.n_cells


def test_too_few_bare_cells_is_unknown_with_no_numbers(served, monkeypatch) -> None:
    lot, serve = served
    bundle, _ = serve()
    monkeypatch.setattr(gq, "MIN_BARE_CELLS", 100_000)
    result = ground_qa(lot, bundle).result
    assert result.status == "unknown" and "bare" in (result.reason or "")
    assert (result.offset_m, result.spread_m, result.n_cells, result.provenance) == (
        None,
        None,
        None,
        None,
    )
    assert json.loads((lot.work / gq.OUTPUT).read_text())["status"] == "unknown"


def test_no_bundle_is_unknown(served, tmp_path) -> None:
    lot, _ = served
    result = ground_qa(lot, tmp_path / "missing").result
    assert result.status == "unknown" and "federal" in (result.reason or "")
    assert result.n_cells is None and result.provenance is None


def test_a_bundle_for_another_ground_is_unknown(served) -> None:
    lot, serve = served
    bundle, _ = serve()
    receipt = json.loads((bundle / "observations.json").read_text())
    receipt["accepted_ground"] = "0" * 64
    (bundle / "observations.json").write_text(json.dumps(receipt))
    result = ground_qa(lot, bundle).result
    assert result.status == "unknown" and "different accepted ground" in (result.reason or "")


def test_a_ground_without_a_conversion_record_is_unknown(lot, tmp_path) -> None:
    _city_lot(lot, datum="CGVD2013")  # the user states the City heights are already CGVD2013
    result = ground_qa(lot, tmp_path / "unused").result
    assert result.status == "unknown"
    assert "converted from CGVD28" in (result.reason or "")


def test_an_hrdem_ground_is_unknown_because_it_is_the_federal_dtm(lot, tmp_path) -> None:
    make_plane_lot(lot, a=0, b=-0.1)
    result = ground_qa(lot, tmp_path / "unused").result
    assert result.status == "unknown" and "federal DTM itself" in (result.reason or "")


def test_a_stale_or_missing_clip_is_refused(served) -> None:
    lot, _ = served
    (lot.work / "dem.tif.provenance.json").unlink()
    with pytest.raises(ValueError, match="clip"):
        ground_qa(lot, lot.root / "none")


def test_the_result_schema_refuses_numbers_on_an_unknown() -> None:
    with pytest.raises(ValueError):
        GroundAccuracy(status="unknown", reason="x", offset_m=0.1)
    with pytest.raises(ValueError):
        GroundAccuracy(status="unknown")


def test_the_cli_reports_a_measurement_and_exits_nonzero_on_unknown(served, tmp_path) -> None:
    lot, serve = served
    bundle, _ = serve()
    runner = CliRunner()
    shutil.rmtree(lot.root / ".studio", ignore_errors=True)
    ok = runner.invoke(app, ["ground-qa", "--lot", str(lot.root), "--surfaces", str(bundle)])
    assert ok.exit_code == 0, ok.output
    assert "offset" in ok.output and "cells" in ok.output
    assert "not derived" in ok.output
    bad = runner.invoke(
        app, ["ground-qa", "--lot", str(lot.root), "--surfaces", str(tmp_path / "none")]
    )
    assert bad.exit_code == 1 and "unknown" in bad.output


def test_pack_numbers_are_untouched(served) -> None:
    # The step only reports: the ground, the bundle and every other project.lock entry stay as
    # they were, and only the ground_qa entry and output are added.
    lot, serve = served
    bundle, _ = serve()
    watched = [lot.work / n for n in ("dem.tif", "dem_mask.tif", "dem.tif.provenance.json")]
    watched += sorted(p for p in bundle.iterdir() if p.is_file())
    watched += [lot.work / "dem_sources.json", lot.work / "site.json", lot.project_yaml]
    before = [f.read_bytes() for f in watched]
    steps_before = json.loads(lot.lock.read_text())
    ground_qa(lot, bundle)
    assert [f.read_bytes() for f in watched] == before
    steps_after = json.loads(lot.lock.read_text())
    assert steps_after.pop(gq.STEP)
    assert steps_after == steps_before


def test_a_federal_raster_declaring_cgvd28_is_unknown(served) -> None:
    lot, serve = served
    bundle, _ = serve()
    path = bundle / "dtm-native.tif"
    with rasterio.open(path) as src:
        data, profile = src.read(1), src.profile
    profile["crs"] = rasterio.crs.CRS.from_string("EPSG:2955+5713")  # CGVD28
    with rasterio.Env(GTIFF_REPORT_COMPD_CS="YES"), rasterio.open(path, "w", **profile) as out:
        out.write(data, 1)
    result = ground_qa(lot, bundle).result
    assert result.status == "unknown" and "CGVD28" in (result.reason or "")
    assert result.offset_m is None and result.n_cells is None


def test_a_cgvd2013_compound_raster_is_accepted_by_the_datum_guard(tmp_path) -> None:
    path = tmp_path / "ok.tif"
    with rasterio.open(
        path, "w", driver="GTiff", width=2, height=2, count=1, dtype="float32",
        crs="EPSG:2955+6647", transform=from_origin(0, 2, 1, 1), nodata=NODATA,
    ) as out:  # fmt: skip
        out.write(np.ones((2, 2), "float32"), 1)
    (tmp_path / "dsm-native.tif").write_bytes(path.read_bytes())
    (tmp_path / "dtm-native.tif").write_bytes(path.read_bytes())
    assert gq._federal_datum_problem(tmp_path) is None


def _grid_case(shift_m: float):
    """Ground 1 m cells with value = column; native 1 m grid shifted east by ``shift_m``."""
    ground = np.tile(np.arange(10, dtype="float64"), (10, 1))
    g_tf = from_origin(0.0, 10.0, 1.0, 1.0)
    n_tf = from_origin(shift_m, 10.0, 1.0, 1.0)
    return ground, np.ones(ground.shape, bool), g_tf, n_tf


def test_a_lopsided_block_is_refused_and_a_centred_one_is_kept() -> None:
    # Each native cell holds exactly one ground centre (a full count), at a known offset from the
    # native cell centre: 0.1 cell is within CENTROID_TOL_CELLS (0.15), 0.3 cell is not.
    for shift, kept in ((0.1, True), (0.3, False)):
        ground, good, g_tf, n_tf = _grid_case(shift)
        mean, covered = gq.block_means(ground, good, g_tf, n_tf, (10, 10), 2955, 1.0)
        interior = covered[1:-1, 1:-2]
        assert interior.all() == kept and (interior.any() == kept), shift
    ground, good, g_tf, n_tf = _grid_case(0.1)
    mean, covered = gq.block_means(ground, good, g_tf, n_tf, (10, 10), 2955, 1.0)
    # native cell c spans x in [c + 0.1, c + 1.1]; it holds the ground centre at x = c + 0.5 + ...
    assert mean[5, 3] == pytest.approx(3.0)  # the centre 3.5 is the one inside [3.1, 4.1]


def test_surfaces_path_is_part_of_the_skip_fingerprint(served, tmp_path) -> None:
    lot, serve = served
    bundle, _ = serve()
    copy = tmp_path / "bundle-copy"
    shutil.copytree(bundle, copy)
    assert not ground_qa(lot, bundle).skipped  # first run
    assert ground_qa(lot, bundle).skipped
    assert not ground_qa(lot, copy).skipped  # same bytes, another path


def test_the_constants_are_the_ones_in_the_adr() -> None:
    adr = (Path(__file__).parent.parent / "docs/adr/0028-ground-accuracy-qa.md").read_text()
    for name in (
        "FOOTPRINT_EXCLUDE_MARGIN_M",
        "DSM_MINUS_DTM_MAX_M",
        "MIN_BARE_CELLS",
        "MIN_FILL",
        "CENTROID_TOL_CELLS",
    ):
        stated = re.search(rf"`{name} = ([0-9.]+)`", adr)
        assert stated, name
        assert float(stated.group(1)) == getattr(gq, name), name
