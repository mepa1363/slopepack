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
    assert set(side.cells) == {"measured"} and side.mask_file == "dem_mask.tif"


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


def _plane_east(n: int = 40, slope: float = 0.01, cell: float = 0.2) -> np.ndarray:
    cols, _ = np.meshgrid(np.arange(n), np.arange(n))
    return 100.0 - slope * cell * cols


def test_a_noise_level_pit_is_filled_and_does_not_break_the_flow() -> None:
    from slopepack.wbt import condition_for_flow

    t = from_origin(705_000, 5_659_100, 0.2, 0.2)
    z = _plane_east()
    valid = np.ones(z.shape, bool)
    pit = z.copy()
    pit[20, 20] -= 0.03  # a 3 cm pit, inside the noise
    cond = condition_for_flow(pit, valid, t, max_depth_m=0.05)
    assert np.allclose(cond[20, 20], z[20, 20], atol=3e-3)  # filled to its lowest rim
    _, acc_plane = d_inf_flow(z, valid, t)
    _, acc_cond = d_inf_flow(cond, valid, t)
    # the row through the pit accumulates like the pit-free plane at the downstream edge
    assert acc_cond[20, -1] == pytest.approx(acc_plane[20, -1], rel=0.02)
    _, acc_raw = d_inf_flow(pit, valid, t)
    assert acc_raw[20, -1] < acc_plane[20, -1] * 0.98  # unconditioned, the pit breaks it


def test_a_real_basin_is_kept() -> None:
    from slopepack.wbt import condition_for_flow

    t = from_origin(705_000, 5_659_100, 0.2, 0.2)
    z = _plane_east()
    z[15:20, 15:20] -= 0.30  # 5 x 5 cells, 30 cm deep: ponding, not noise
    cond = condition_for_flow(z, np.ones(z.shape, bool), t, max_depth_m=0.05)
    assert np.array_equal(cond, z)  # nothing to fill: the basin is deeper than the limit


def test_conditioning_never_touches_invalid_cells_or_the_input() -> None:
    from slopepack.wbt import condition_for_flow

    t = from_origin(705_000, 5_659_100, 0.2, 0.2)
    z = _plane_east()
    z[20, 20] -= 0.03
    valid = np.ones(z.shape, bool)
    valid[5, 5] = False
    before = z.copy()
    cond = condition_for_flow(z, valid, t, max_depth_m=0.05)
    assert np.array_equal(z, before)  # input untouched
    assert cond[5, 5] == z[5, 5]
