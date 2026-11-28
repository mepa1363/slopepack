"""Exact 4-parameter registration and source-aware fusion on synthetic inputs."""

import numpy as np
import pytest

pytest.importorskip("open3d")

from slopepack.scan_fit import ManualSeed, Pose, fit_rigid, metric_z_up  # noqa: E402


def test_recovers_known_heading_and_translation_without_tilt_or_scale() -> None:
    grid = np.linspace(-3, 3, 31)
    x, y = (a.ravel() for a in np.meshgrid(grid, grid))
    z = 0.035 * x**3 + 0.08 * y**2 + 0.02 * x * y
    target = np.column_stack((x, y, z))
    normals = np.column_stack((-0.105 * x**2 - 0.02 * y, -0.16 * y - 0.02 * x, np.ones(x.size)))
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    truth = Pose(x=0.73, y=-1.21, z=0.38, heading_deg=17.3)
    scan = (target - [truth.x, truth.y, truth.z]) @ truth.rotation()
    result = fit_rigid(
        scan,
        target,
        normals,
        Pose(x=0.65, y=-1.15, z=0.31, heading_deg=16.0),
        max_distance_m=0.45,
        huber_m=0.075,
    )
    assert result.status == "pass" and result.pose is not None
    assert (result.pose.x, result.pose.y, result.pose.z) == pytest.approx(
        (0.73, -1.21, 0.38), abs=0.02
    )
    assert result.pose.heading_deg == pytest.approx(17.3, abs=0.2)
    assert result.rms_m < 1e-5
    assert np.linalg.det(result.pose.rotation()) == pytest.approx(1)
    assert result.pose.rotation()[2].tolist() == [0, 0, 1]


def test_flat_ground_zero_residual_does_not_make_fit_observable() -> None:
    x, y = (a.ravel() for a in np.meshgrid(np.arange(8), np.arange(8)))
    target = np.column_stack((x, y, np.zeros(x.shape)))
    normals = np.tile([0, 0, 1], (len(x), 1))
    result = fit_rigid(
        target,
        target,
        normals,
        Pose(x=0, y=0, z=0, heading_deg=0),
        max_distance_m=1,
        huber_m=0.1,
    )
    assert result.status == "unknown" and result.pose is None
    assert "observable" in result.reason


def test_near_flat_ground_cannot_normalize_away_weak_sensitivity() -> None:
    x, y = (a.ravel() for a in np.meshgrid(np.linspace(-3, 3, 7), np.linspace(-3, 3, 7)))
    target = np.column_stack((x, y, 1e-9 * (x**3 + y**2 + x * y)))
    normals = np.column_stack((-1e-9 * (3 * x**2 + y), -1e-9 * (2 * y + x), np.ones(x.size)))
    result = fit_rigid(
        target,
        target,
        normals,
        Pose(x=0, y=0, z=0, heading_deg=0),
        max_distance_m=1,
        huber_m=0.1,
    )
    assert result.status == "unknown" and "observable" in result.reason


def test_manual_seed_requires_explicit_crs_and_vertical_datum() -> None:
    from pydantic import ValidationError

    raw = {
        "version": 1,
        "scan_sha256": "a" * 64,
        "parameters": {"x": 705000, "y": 5659000, "z": 1000, "heading_deg": 0},
    }
    with pytest.raises(ValidationError, match="crs"):
        ManualSeed.model_validate(raw)
    with pytest.raises(ValidationError, match="vertical_datum"):
        ManualSeed.model_validate(raw | {"crs": "EPSG:2955", "vertical_datum": "CGVD28"})


def test_arkit_y_up_basis_preserves_handedness_and_metres() -> None:
    result = metric_z_up(np.eye(3), "Y")
    assert np.array_equal(result, [[1, 0, 0], [0, 0, 1], [0, -1, 0]])
    assert np.linalg.det(result) == 1
    assert np.linalg.norm(result, axis=1).tolist() == [1, 1, 1]


def test_merge_uses_cell_minima_and_one_metre_feather() -> None:
    from affine import Affine

    from slopepack.steps.fuse import merge_ground

    z = np.full((4, 4), 1000.0)
    mask = np.ones(z.shape, dtype="uint8")
    transform = Affine.translation(705000, 5659004) @ Affine.scale(1, -1)
    east, north = (v.ravel() for v in np.meshgrid(np.arange(10, 30), np.arange(10, 30)))
    xy = np.column_stack((705000 + (east + 0.5) / 10, 5659004 - (north + 0.5) / 10))
    ground = np.column_stack((xy, np.full(len(xy), 1002.0)))
    scan = np.concatenate((ground, ground + [0, 0, 0.4]))
    fused, sources, grid = merge_ground(z, mask, transform, "EPSG:2955", scan)
    assert grid.a == 0.1 and grid.e == -0.1
    assert (fused[3, 3], sources[3, 3]) == (1000, 1)
    assert (fused[14, 14], sources[14, 14]) == (1001, 4)
    assert (fused[19, 19], sources[19, 19]) == (1002, 3)


def test_real_fuse_step_publishes_and_rejects_stale_surface(lot, tmp_path) -> None:
    import json

    import rasterio
    from shapely.geometry import box, mapping

    from slopepack.provenance import read_raster_sidecar
    from slopepack.qa_calibration import content_sha256
    from slopepack.scene_contract import SceneManifest
    from slopepack.steps.fuse import fuse, surface_inputs
    from slopepack.steps.scene import compile_scene
    from tests.conftest import make_plane_lot

    make_plane_lot(lot, a=0, b=0)
    base = lot.work / "dem.tif"
    east, north = 705000, 5659000

    def height(x, y):
        return 1000 + 0.003 * x**3 + 0.012 * y**2 + 0.005 * x * y

    with rasterio.open(base, "r+") as dem:
        r, c = np.indices(dem.shape)
        x, y = dem.transform @ (c + 0.5, r + 0.5)
        z = dem.read(1)
        valid = z != dem.nodata
        z[valid] = height(x[valid] - east, y[valid] - north)
        dem.write(z, 1)
    original = content_sha256(base)

    x, y = (values.ravel() for values in np.meshgrid(np.arange(1.5, 8.5), np.arange(1.5, 8.5)))
    scan = tmp_path / "controls.xyz"
    np.savetxt(scan, np.column_stack((x, y, height(x, y).astype("float32") - 1000)))
    x, y = (
        values.ravel() for values in np.meshgrid(np.arange(1.05, 8, 0.1), np.arange(1.05, 8, 0.1))
    )
    ground = tmp_path / "ground.xyz"
    np.savetxt(ground, np.column_stack((x, y, height(x, y) - 1000)))
    metadata = tmp_path / "scan.json"
    info = {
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
    metadata.write_text(json.dumps(info))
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
    assert report["parameters"] == {"x": east, "y": north, "z": 1000, "heading_deg": 0}
    assert report["independent_accuracy_status"] == "unknown"
    selected, _, _ = surface_inputs(lot, True)
    assert selected == lot.work / "dem_fused.tif"
    assert content_sha256(base) == original
    prov = read_raster_sidecar(selected)
    assert prov.mask_values["scan_measured"] == 3 and prov.mask_values["feathered"] == 4
    assert prov.cells["scan_measured"].sigma_v_m > 0.03
    with rasterio.open(selected) as dem:
        assert dem.res == (0.1, 0.1) and dem.crs.to_epsg() == 2955
    assert fuse(lot, scan, metadata, initial=initial, ground_path=ground) == report

    from slopepack.steps.check import check
    from slopepack.steps.derive import derive
    from slopepack.steps.package import package
    from tests.synthetic import feature, write_options

    derive(lot, fused=True)
    package(lot, no_pdf=True, fused=True)
    packed = json.loads((lot.pack / "pack.json").read_text())
    assert packed["heightfield"]["cell_m"] == 0.1
    exported = compile_scene(lot, tmp_path / "fused-scene", fused=True)
    portable = SceneManifest.model_validate_json(exported.read_bytes())
    masks = {mask.role: mask for mask in portable.surface_masks}
    for role, name in (
        ("surface_status", "dem_fused_status.tif"),
        ("surface_source", "dem_fused_source.tif"),
    ):
        asset = masks[role].asset
        assert content_sha256(exported.parent / asset.path) == asset.sha256
        assert asset.sha256 == content_sha256(lot.work / name)
    assert masks["surface_source"].classes == prov.mask_values
    assert portable.provenance["dem_source.scan_measured"] == prov.cells["scan_measured"]
    assert portable.origin.model_dump() == packed["origin"]
    with pytest.raises(ValueError, match="different DEM"):
        package(lot, no_pdf=True)

    for geometry, accepted in [
        (box(east + 1, north + 1, east + 8, north + 8), False),
        (box(east + 4, north + 4, east + 5, north + 5), True),
    ]:
        write_options(
            lot.root / "options.gpkg",
            terraces=[feature(geometry, option="A", level_m=1000, surface="patio")],
        )
        check(lot, fused=True)
        if accepted:
            assert compile_scene(lot, tmp_path / "measured-fused", option="A", fused=True).is_file()
            package(lot, no_pdf=True, fused=True)
        else:
            with pytest.raises(ValueError, match="missing or inferred ground"):
                compile_scene(lot, tmp_path / "feathered-fused", option="A", fused=True)
            with pytest.raises(ValueError, match="missing or inferred ground"):
                package(lot, no_pdf=True, fused=True)

    with pytest.raises(ValueError, match="belongs to a different scan"):
        fuse(lot, ground, metadata, initial=initial, ground_path=scan)
    assert not selected.exists()
    assert fuse(lot, scan, metadata, initial=initial, ground_path=ground)["status"] == "pass"

    info.pop("hard_ground")
    metadata.write_text(json.dumps(info))
    with pytest.raises(ValueError, match="unresolved or stale"):
        surface_inputs(lot, True)
    refused = fuse(lot, scan, metadata, initial=initial, ground_path=ground)
    assert refused["status"] == "unknown" and "no confirmed" in refused["reason"]
    assert not selected.exists()
    with pytest.raises(ValueError, match="unresolved or stale"):
        surface_inputs(lot, True)
    assert surface_inputs(lot, False)[0] == base


def test_scan_metadata_refuses_unknown_scale_and_gravity() -> None:
    from pydantic import ValidationError

    from slopepack.steps.fuse import ScanInfo

    record = {
        "up_axis": "Y",
        "source": "synthetic",
        "acquired": "2026-11-27",
        "sigma_v_m": 0.03,
        "sigma_h_m": 0.03,
        "ground_only": True,
    }
    with pytest.raises(ValidationError, match="units"):
        ScanInfo.model_validate(record)
    with pytest.raises(ValidationError, match="gravity_aligned"):
        ScanInfo.model_validate(record | {"units": "m", "gravity_aligned": False})


def test_fused_horizontal_provenance_preserves_reference_uncertainty(lot) -> None:
    from affine import Affine

    from slopepack.provenance import read_raster_sidecar
    from slopepack.steps.fuse import FUSED_FILES, ScanInfo, _publish_surface
    from tests.conftest import make_plane_lot

    make_plane_lot(lot, a=0, b=0)
    base = read_raster_sidecar(lot.work / "dem.tif")
    for name, entry in base.cells.items():
        base.cells[name] = entry.model_copy(update={"sigma_h_m": 2.0})
    info = ScanInfo.model_validate(
        {
            "units": "m",
            "gravity_aligned": True,
            "up_axis": "Z",
            "ground_only": True,
            "source": "synthetic scan",
            "acquired": "2026-11-27",
            "sigma_v_m": 0.03,
            "sigma_h_m": 0.03,
            "hard_ground": {
                "crs": "EPSG:2955",
                "source": "confirmed pad",
                "acquired": "2026",
                "status": "user-confirmed",
                "polygons": [],
            },
            "wall_planes": [
                {
                    "crs": "EPSG:2955",
                    "vertical_datum": "CGVD2013",
                    "start": [705000, 5659000],
                    "end": [705001, 5659000],
                    "bottom_m": 1000,
                    "top_m": 1001,
                    "sigma_h_m": 2.5,
                    "source": "surveyed wall",
                    "acquired": "2026",
                    "status": "measured",
                }
            ],
        }
    )
    grid = Affine.translation(705000, 5659001) @ Affine.scale(0.1, -0.1)
    _publish_surface(
        lot,
        base,
        np.full((2, 2), 1000.0),
        np.array([[1, 2], [3, 4]], dtype="uint8"),
        grid,
        info,
        0.04,
    )
    detailed = read_raster_sidecar(lot.work / "dem_fused.tif")
    expected = np.sqrt(0.03**2 + 2.5**2 + 0.04**2)
    assert detailed.cells["measured"].sigma_h_m == 2
    assert detailed.cells["scan_measured"].sigma_h_m == pytest.approx(expected)
    assert detailed.cells["feathered"].sigma_h_m == pytest.approx(expected)
    from slopepack.provenance import RasterProvenance

    fallback = RasterProvenance.model_validate_json((lot.work / FUSED_FILES[4]).read_text())
    assert all(entry.sigma_h_m >= 2 for entry in fallback.cells.values())
