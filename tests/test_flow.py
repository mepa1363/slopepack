import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from slopepack.provenance import read_raster_sidecar
from slopepack.steps.derive import derive
from slopepack.wbt import WBT_VERSION, WbtError, d_inf_flow, get_wbt
from tests.conftest import make_plane_lot

T = from_origin(705_000, 5_659_100, 1, 1)


def _grid(n: int = 9):
    cols, rows = np.meshgrid(np.arange(n), np.arange(n))
    return cols, rows


def test_binary_is_the_pinned_build() -> None:
    assert WBT_VERSION in get_wbt().version()


def test_east_dipping_plane_flows_east_and_accumulates_a_row() -> None:
    cols, _ = _grid()
    d, a = d_inf_flow(100.0 - 0.5 * cols, np.ones((9, 9), bool), T)
    assert (d[4, :8] == 90.0).all()
    assert d[4, 8] == -1  # the edge cell has no downslope neighbour inside the grid
    assert list(a[4]) == [1, 2, 3, 4, 5, 6, 7, 8, 9]


def test_south_flow_is_180_degrees() -> None:
    _, rows = _grid()
    d, _ = d_inf_flow(100.0 - 0.5 * rows, np.ones((9, 9), bool), T)
    assert (d[:8, 4] == 180.0).all()


def test_invalid_cells_are_nodata_and_swallow_flow() -> None:
    cols, rows = _grid()
    valid = np.ones((9, 9), bool)
    valid[4, 4] = False
    d, a = d_inf_flow(100.0 - 0.5 * cols, valid, T)
    assert np.isnan(d[4, 4]) and np.isnan(a[4, 4])
    assert a[4, 5] == 1.0  # water that entered the house does not re-emerge downstream


def test_flat_ground_has_no_direction_and_no_pit_filling() -> None:
    d, a = d_inf_flow(np.full((9, 9), 100.0), np.ones((9, 9), bool), T)
    assert (d == -1).all() and (a == 1).all()


def test_contributing_area_is_in_square_metres_not_cells() -> None:
    cols, _ = _grid()
    t2 = from_origin(705_000, 5_659_100, 2, 2)  # 2 m cells: each cell is 4 m^2
    _, a = d_inf_flow(100.0 - 0.5 * cols, np.ones((9, 9), bool), t2)
    assert list(a[4]) == [4, 8, 12, 16, 20, 24, 28, 32, 36]


def test_check_grid_refuses_changed_transform_or_shape() -> None:
    from slopepack.wbt import check_grid

    check_grid(T, (9, 9), T, (9, 9))
    with pytest.raises(WbtError, match="changed the grid"):
        check_grid(from_origin(0, 0, 2, 2), (9, 9), T, (9, 9))
    with pytest.raises(WbtError, match="changed the grid"):
        check_grid(T, (9, 8), T, (9, 9))


def test_derive_writes_flow_rasters_with_exact_values(lot) -> None:
    make_plane_lot(lot, a=-0.3, b=0.0)  # descends east at 30 %, well above the aspect threshold
    derive(lot)
    with (
        rasterio.open(lot.work / "flow_dir_deg.tif") as fd,
        rasterio.open(lot.work / "flow_acc_m2.tif") as fa,
        rasterio.open(lot.work / "dem_mask.tif") as m,
    ):
        r, c = fd.index(705_005.5, 5_659_005.5)
        assert fd.read(1)[r, c] == 90.0
        # cells run from the buffered parcel's west edge (x = 704995) to this cell: 11 of them
        assert fa.read(1)[r, c] == pytest.approx(11.0)
        inferred = m.read(1) == 2
        assert (fd.read(1)[inferred] == fd.nodata).all()
        assert (fa.read(1)[inferred] == fa.nodata).all()
    side = read_raster_sidecar(lot.work / "flow_acc_m2.tif")
    assert side.cells["measured"].quantity == "area_m2"
    assert "D-infinity" in side.cells["measured"].method
    assert "measured" in side.cells and side.mask_file == "flow_mask.tif"


def test_flow_direction_is_nodata_on_gentle_ground(lot) -> None:
    make_plane_lot(lot, a=-0.1, b=0.0)  # 10 % is inside the slope noise: direction unknown
    derive(lot)
    with (
        rasterio.open(lot.work / "flow_dir_deg.tif") as fd,
        rasterio.open(lot.work / "flow_acc_m2.tif") as fa,
    ):
        r, c = fd.index(705_005.5, 5_659_005.5)
        assert fd.read(1)[r, c] == fd.nodata
        assert fa.read(1)[r, c] == pytest.approx(11.0)  # accumulation is still computed


def test_missing_flow_sidecar_makes_derive_rerun(lot) -> None:
    make_plane_lot(lot, a=-0.3, b=0.0)
    derive(lot)
    (lot.work / "flow_acc_m2.tif.provenance.json").unlink()
    assert not derive(lot)["skipped"]
    assert (lot.work / "flow_acc_m2.tif.provenance.json").exists()


def test_binary_is_hashed_before_it_is_run(monkeypatch) -> None:
    import subprocess

    import whitebox.whitebox_tools as wt

    import slopepack.wbt as w

    ran: list[str] = []
    monkeypatch.setitem(w.PINNED_SHA256, w.platform_key(), "0" * 64)
    monkeypatch.setattr(wt, "Popen", lambda *a, **k: ran.append("popen"))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: ran.append("run"))
    with pytest.raises(WbtError, match="does not match"):
        w.get_wbt()
    assert ran == [], "the binary must not run before its hash is verified"


def test_missing_binary_is_not_downloaded_by_get_wbt(monkeypatch, tmp_path) -> None:
    import slopepack.wbt as w

    monkeypatch.setattr(w, "binary_path", lambda: tmp_path / "whitebox_tools")
    with pytest.raises(WbtError, match="wbt fetch"):
        w.get_wbt()


def test_unpinned_platform_is_refused_without_running(monkeypatch) -> None:
    import slopepack.wbt as w

    monkeypatch.setattr(w, "platform_key", lambda: "plan9-mips")
    with pytest.raises(WbtError, match="no pinned sha256"):
        w.get_wbt()


def test_the_binary_that_runs_is_the_private_copy() -> None:
    wbt = get_wbt()
    assert "slopepack-wbt-" in wbt.exe_path
    assert wbt.exe_path != str(__import__("slopepack.wbt", fromlist=["x"]).binary_path().parent)


def _plane_east(n: int = 40, slope: float = 0.01, cell: float = 0.2, base: float = 100.0):
    cols, _ = np.meshgrid(np.arange(n), np.arange(n))
    return base - slope * cell * cols


T02 = from_origin(705_000, 5_659_100, 0.2, 0.2)
OK = np.ones((40, 40), bool)


@pytest.mark.parametrize("base", [100.0, 1050.0])
def test_a_noise_level_pit_is_smoothed_and_does_not_break_the_flow(base: float) -> None:
    from slopepack.wbt import condition_for_flow

    z = _plane_east(base=base)
    pit = z.copy()
    pit[20, 20] -= 0.03  # a 3 cm pit, inside the noise
    cond, changed = condition_for_flow(pit, OK, T02, max_depth_m=0.05)
    assert changed.sum() == 1 and changed[20, 20]
    # a plane is its own harmonic interpolation: the pit cell returns to the plane
    assert cond[20, 20] == pytest.approx(z[20, 20], abs=1e-6)
    _, acc_plane = d_inf_flow(z, OK, T02)
    _, acc_cond = d_inf_flow(cond, OK, T02)
    assert acc_cond[20, -1] == pytest.approx(acc_plane[20, -1], rel=0.02)
    _, acc_raw = d_inf_flow(pit, OK, T02)
    assert acc_raw[20, -1] < acc_plane[20, -1] * 0.98  # unconditioned, the pit breaks it


def test_a_real_basin_is_kept() -> None:
    from slopepack.wbt import condition_for_flow

    z = _plane_east()
    z[15:20, 15:20] -= 0.30  # 5 x 5 cells, 30 cm deep: ponding, not noise
    cond, changed = condition_for_flow(z, OK, T02, max_depth_m=0.05)
    assert not changed.any() and np.array_equal(cond, z)


def test_depth_limit_and_its_shrinking_with_the_region_size() -> None:
    from slopepack.wbt import condition_for_flow

    for depth, expect in ((0.04, True), (0.09, False)):  # rim is 0.002 above the plane cell
        z = _plane_east()
        z[20, 20] -= depth
        _, changed = condition_for_flow(z, OK, T02, max_depth_m=0.05)
        assert changed.any() == expect, depth
    # a 4-cell pit 0.04 deep is not noise: the limit is 0.05 / sqrt(4) = 0.025
    z = _plane_east()
    z[20:22, 20:22] -= 0.04
    _, changed = condition_for_flow(z, OK, T02, max_depth_m=0.05)
    assert not changed.any()


def test_a_diagonal_chain_is_one_depression() -> None:
    from slopepack.wbt import condition_for_flow

    z = _plane_east()
    for k in range(6):  # a deep diagonal arm: cells touch only at corners
        z[10 + k, 10 + k] -= 0.30
    z[14, 12] -= 0.02  # a shallow cell touching the chain only at the corner of (13, 13)
    _, changed = condition_for_flow(z, OK, T02, max_depth_m=0.05)
    assert not changed.any()  # 8-connected: it belongs to the deep depression


def test_shallow_and_deep_pits_in_one_grid() -> None:
    from slopepack.wbt import condition_for_flow

    z = _plane_east()
    z[8, 8] -= 0.03  # noise
    z[25:30, 25:30] -= 0.30  # real
    cond, changed = condition_for_flow(z, OK, T02, max_depth_m=0.05)
    assert changed[8, 8] and not changed[25:30, 25:30].any()
    assert np.array_equal(cond[25:30, 25:30], z[25:30, 25:30])


def test_invalid_cells_and_the_input_are_never_changed() -> None:
    from slopepack.wbt import condition_for_flow

    z = _plane_east()
    z[20, 20] -= 0.03
    valid = OK.copy()
    valid[10:14, 10:14] = False  # the house hole
    before = z.copy()
    cond, changed = condition_for_flow(z, valid, T02, max_depth_m=0.05)
    assert np.array_equal(z, before)
    assert not changed[~valid].any() and np.array_equal(cond[~valid], z[~valid])


def test_relaxation_keeps_a_gradient_and_makes_no_new_pits() -> None:
    from slopepack.wbt import _relax, count_new_pits

    z = _plane_east()
    free = np.zeros(z.shape, bool)
    free[18:22, 18:22] = True
    z[free] = 99.0  # a flat-bottomed hole, as filling would leave it
    out = _relax(z, free, OK)
    assert np.array_equal(out[~free], z[~free])
    assert np.all(np.diff(out[20, 17:23]) < 0)  # strictly falling toward the east
    assert count_new_pits(z, out, OK, free) == 0


def test_run_retries_a_call_that_wrote_nothing_and_reports_it(tmp_path) -> None:
    import slopepack.wbt as w

    out = tmp_path / "o.tif"
    calls: list[int] = []

    def flaky(cb) -> None:
        calls.append(1)
        cb(f"attempt {len(calls)}")
        if len(calls) >= 2:
            out.write_bytes(b"data")

    w.RETRIES.clear()
    w._run(flaky, out, "toy")
    assert len(calls) == 2 and w.RETRIES == ["toy needed 2 attempts"]

    def never(cb) -> None:
        cb("thread 'main' panicked")

    with pytest.raises(WbtError, match="panicked"):
        w._run(never, tmp_path / "x.tif", "toy", attempts=2)


def test_derive_marks_conditioned_flow_cells_inferred(lot, monkeypatch) -> None:
    import slopepack.steps.derive as dmod

    make_plane_lot(lot, a=-0.05, b=0.0)  # 1 m cells: the plane falls 5 cm per cell

    real = dmod.condition_for_flow

    def with_a_pit(z, valid, transform, max_depth_m):
        from scipy import ndimage

        z2 = z.copy()
        # a cell whose whole 7 x 7 neighbourhood is valid, so water cannot leave through nodata
        inner = ndimage.binary_erosion(valid, structure=np.ones((7, 7)))
        r, c = np.nonzero(inner)
        k = len(r) // 2
        z2[r[k], c[k]] -= 0.15  # 15 cm below its cell; the east rim is 5 cm lower: a 10 cm pit
        out = real(z2, valid, transform, max_depth_m)
        return out

    monkeypatch.setattr(dmod, "condition_for_flow", with_a_pit)
    result = derive(lot)
    assert any("noise-level pits were smoothed" in n for n in result["notes"])
    with rasterio.open(lot.work / "flow_mask.tif") as m:
        assert (m.read(1) == 2).sum() >= 1
    side = read_raster_sidecar(lot.work / "flow_acc_m2.tif")
    assert set(side.cells) == {"measured", "inferred"}
    assert side.mask_file == "flow_mask.tif" and side.mask_values["inferred"] == 2


def test_priority_flood_fill_exact_answers() -> None:
    from slopepack.wbt import priority_flood_fill

    z = np.full((7, 7), 10.0)
    z[2:5, 2:5] = 5.0  # a 3 x 3 bowl inside a rim at 10
    z[3, 3] = 2.0
    filled = priority_flood_fill(z, np.ones(z.shape, bool))
    assert np.all(filled[2:5, 2:5] == 10.0)  # the whole bowl fills to the rim
    assert np.array_equal(filled[z == 10.0], z[z == 10.0])

    # a bowl with a notch in its rim spills at the notch height
    z2 = z.copy()
    z2[3, 1] = 7.0  # the rim cell west of the bowl is lower, and so is the edge cell beyond it
    z2[3, 0] = 7.0
    f2 = priority_flood_fill(z2, np.ones(z.shape, bool))
    assert np.all(f2[2:5, 2:5] == 7.0)


def test_priority_flood_fill_treats_invalid_neighbours_as_outlets() -> None:
    from slopepack.wbt import priority_flood_fill

    z = np.full((5, 5), 10.0)
    z[2, 2] = 1.0  # a pit
    valid = np.ones(z.shape, bool)
    assert priority_flood_fill(z, valid)[2, 2] == 10.0
    valid[1, 1] = False  # a hole touching the pit diagonally: water leaves through it
    assert priority_flood_fill(z, valid)[2, 2] == 1.0
    assert np.isnan(priority_flood_fill(z, valid)[1, 1])
