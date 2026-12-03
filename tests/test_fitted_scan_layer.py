"""M8-01: the scan placed by the 4-parameter fit is a pack layer, and the fit is tight."""

import json

import numpy as np
import pytest

pytest.importorskip("open3d")

from slopepack.scan_fit import Pose, fit_rigid, search_headings  # noqa: E402

EAST, NORTH, HEIGHT = 705123.456, 5659876.543, 1042.17
TRUTH = (0.7314, -1.2087, 0.3829, 137.4321)


def _surface(grid: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    x, y = (a.ravel() for a in np.meshgrid(grid, grid))
    z = 0.035 * x**3 + 0.08 * y**2 + 0.02 * x * y
    target = np.column_stack((x, y, z))
    normals = np.column_stack((-0.105 * x**2 - 0.02 * y, -0.16 * y - 0.02 * x, np.ones(x.size)))
    return target, normals / np.linalg.norm(normals, axis=1)[:, None]


@pytest.mark.parametrize("sigma_m", [0.0, 0.0005])
@pytest.mark.parametrize("solver", ["fit_rigid", "search_headings"])
def test_recovers_site_offset_within_1mm_and_0_01_degree(sigma_m: float, solver: str) -> None:
    target, normals = _surface(np.linspace(-3, 3, 31))
    # Controls sit at site scale (UTM easting and northing) minus a local origin, as fuse does.
    site = target + [EAST, NORTH, HEIGHT]
    origin = np.array((EAST, NORTH, HEIGHT))
    truth = Pose(x=EAST + TRUTH[0], y=NORTH + TRUTH[1], z=HEIGHT + TRUTH[2], heading_deg=TRUTH[3])
    noise = np.random.default_rng(20261202).normal(0, sigma_m, site.shape)
    local_truth = truth.model_copy(update={"x": TRUTH[0], "y": TRUTH[1], "z": TRUTH[2]})
    scan = (site + noise - [truth.x, truth.y, truth.z]) @ truth.rotation()
    if solver == "fit_rigid":
        seed = local_truth.model_copy(
            update={
                "x": TRUTH[0] + 0.08,
                "y": TRUTH[1] - 0.06,
                "z": TRUTH[2] + 0.05,
                "heading_deg": TRUTH[3] - 1.4,
            }
        )
        fit = fit_rigid(scan, site - origin, normals, seed, max_distance_m=0.45, huber_m=0.075)
    else:
        rough = local_truth.model_copy(update={"heading_deg": 0.0})
        fit = search_headings(
            scan, site - origin, normals, rough, max_distance_m=0.45, huber_m=0.075
        )
    assert fit.status == "pass" and fit.pose is not None, fit.reason
    got = (fit.pose.x, fit.pose.y, fit.pose.z)
    assert max(abs(g - t) for g, t in zip(got, TRUTH[:3], strict=True)) <= 0.001
    assert abs((fit.pose.heading_deg - TRUTH[3] + 180) % 360 - 180) <= 0.01
    # Rigid motion: distances between scan points are preserved (no scale, no tilt).
    placed = fit.pose.forward(scan)
    assert np.allclose(
        np.linalg.norm(placed[:50] - placed[50:100], axis=1),
        np.linalg.norm(scan[:50] - scan[50:100], axis=1),
        atol=1e-9,
    )


def _fused_lot(lot, tmp_path):
    import rasterio
    from shapely.geometry import box, mapping

    from slopepack.qa_calibration import content_sha256
    from slopepack.steps.fuse import fuse
    from tests.conftest import make_plane_lot

    make_plane_lot(lot, a=0, b=0)
    east, north = 705000, 5659000

    def height(x, y):
        return 1000 + 0.003 * x**3 + 0.012 * y**2 + 0.005 * x * y

    with rasterio.open(lot.work / "dem.tif", "r+") as dem:
        r, c = np.indices(dem.shape)
        x, y = dem.transform @ (c + 0.5, r + 0.5)
        z = dem.read(1)
        valid = z != dem.nodata
        z[valid] = height(x[valid] - east, y[valid] - north)
        dem.write(z, 1)
    x, y = (v.ravel() for v in np.meshgrid(np.arange(1.5, 8.5), np.arange(1.5, 8.5)))
    scan = tmp_path / "controls.xyz"
    np.savetxt(scan, np.column_stack((x, y, height(x, y).astype("float32") - 1000)))
    x, y = (v.ravel() for v in np.meshgrid(np.arange(1.05, 8, 0.1), np.arange(1.05, 8, 0.1)))
    ground = tmp_path / "ground.xyz"
    np.savetxt(ground, np.column_stack((x, y, height(x, y) - 1000)))
    metadata = tmp_path / "scan.json"
    metadata.write_text(
        json.dumps(
            {
                "units": "m",
                "gravity_aligned": True,
                "up_axis": "Z",
                "ground_only": False,
                "source": "synthetic XYZ",
                "acquired": "2026-11-27",
                "sigma_v_m": 0.03,
                "sigma_h_m": 0.03,
                "hard_ground": {
                    "crs": "EPSG:2955",
                    "source": "synthetic controls",
                    "acquired": "2026-11-27",
                    "status": "measured",
                    "polygons": [mapping(box(east + 1, north + 1, east + 8, north + 8))],
                },
            }
        )
    )
    initial = tmp_path / "initial.json"
    initial.write_text(
        json.dumps(
            {
                "version": 1,
                "crs": "EPSG:2955",
                "vertical_datum": "CGVD2013",
                "scan_sha256": content_sha256(scan),
                "parameters": {"x": east, "y": north, "z": 1000, "heading_deg": 0},
            }
        )
    )
    report = fuse(lot, scan, metadata, initial=initial, ground_path=ground)
    assert report["status"] == "pass", report["reason"]
    return report, scan


def test_fused_pack_carries_the_fitted_scan_layer(lot, tmp_path) -> None:
    from slopepack.steps.derive import derive
    from slopepack.steps.package import package

    report, scan = _fused_lot(lot, tmp_path)
    derive(lot, fused=True)
    package(lot, no_pdf=True, fused=True)
    packed = json.loads((lot.pack / "pack.json").read_text())
    layer = packed["fitted_scan"]
    origin = packed["origin"]
    raw = np.loadtxt(scan)
    shift = [705000 - origin["e"], 5659000 - origin["n"], 1000 - origin["h"]]
    assert len(layer["points"]) == 49
    assert np.allclose(layer["points"], raw + shift, atol=1e-3)
    assert layer["frame"] == "pack-local" and layer["status"] == "measured"
    assert layer["parameters"] == report["parameters"]
    assert layer["registration_rms_m"] == report["registration_rms_m"]
    from slopepack.provenance import read_raster_sidecar

    cell = read_raster_sidecar(lot.work / "dem_fused.tif").cells["scan_measured"]
    assert (layer["sigma_v_m"], layer["sigma_h_m"]) == (cell.sigma_v_m, cell.sigma_h_m)
    assert layer["sigma_v_m"] > 0.03  # includes the reference terrain, not the scan alone
    assert layer["independent_accuracy_status"] == "unknown"
    assert layer["sha256"] == report["scan_sha256"]

    scan.write_text(scan.read_text() + "1 1 1\n")
    with pytest.raises(ValueError, match="unresolved or stale"):
        package(lot, no_pdf=True, fused=True)


def test_unfused_pack_has_no_fitted_scan(lot) -> None:
    from slopepack.steps.derive import derive
    from slopepack.steps.package import package
    from tests.conftest import make_plane_lot

    make_plane_lot(lot, a=0, b=0)
    derive(lot)
    package(lot, no_pdf=True)
    assert "fitted_scan" not in json.loads((lot.pack / "pack.json").read_text())
