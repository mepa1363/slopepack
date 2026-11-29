"""Regression checks for binding private observations and preserving source files."""

import hashlib

import numpy as np
import pytest
from compare_terrain import verify_source_roles
from prepare_property import check_source_pack, placed_points, prepare

from slopepack.project import Lock
from slopepack.steps.clip import SOURCE_NAMES
from slopepack.steps.exports import FILES as DATA_FILES


def test_scan_to_east_up_south(tmp_path):
    scan = tmp_path / "original.ply"
    scan.write_bytes(
        b"ply\nformat ascii 1.0\nelement vertex 1\n"
        b"property float x\nproperty float y\nproperty float z\nend_header\n"
        b"3 3 6\n"
    )
    origin = dict(e=500, n=800, h=1200, crs="EPSG:2955", vdatum="CGVD2013")
    placement = dict(
        version=1,
        kind="visual_scan_placement",
        scan_sha256=hashlib.sha256(scan.read_bytes()).hexdigest(),
        origin=origin,
        source_pivot=[2, 2, 3],
        source_up_axis="Z",
        uniform_scale=2,
        quaternion_three_east_up_south=[0, 0, 2**-0.5, 2**-0.5],
        pivot=dict(easting=510, northing=780, elevation=1210),
    )
    xyz, _, count, _ = placed_points(scan, placement, origin)
    # Subtract PLY pivot, Z-up -> Y-up, scale by two, turn 90° around Z, then translate.
    assert count == 1
    np.testing.assert_allclose(xyz, [[4, 12, 18]])
    with pytest.raises(ValueError, match="frame"):
        placed_points(scan, placement, {**origin, "vdatum": "other"})
    with pytest.raises(ValueError, match="different PLY"):
        placed_points(scan, {**placement, "scan_sha256": "0" * 64}, origin)
    with pytest.raises(ValueError, match="separate"):
        prepare(tmp_path, scan, tmp_path / "placement.json", scan)
    assert hashlib.sha256(scan.read_bytes()).hexdigest() == placement["scan_sha256"]


def test_receipt_rejects_swapped_surface_and_cad(tmp_path):
    (tmp_path / "data").mkdir()
    outputs = [
        tmp_path / name for name in ("pack.json", "terrain.bin.gz", "index.html", "site.dxf")
    ]
    outputs.extend(tmp_path / "data" / name for name in DATA_FILES)
    for path in outputs:
        path.write_bytes(b"original")
    Lock(tmp_path / "package.lock").record("package", "fixture", outputs)
    check_source_pack(tmp_path)
    for name in ("terrain.bin.gz", "site.dxf"):
        (tmp_path / name).write_bytes(b"switched")
        with pytest.raises(ValueError, match="receipt"):
            check_source_pack(tmp_path)
        (tmp_path / name).write_bytes(b"original")


def test_comparison_binds_each_ground_source_to_its_role():
    federal, municipal = (
        {"provenance": {"dem": {"measured": {"source": SOURCE_NAMES[key]}}}}
        for key in ("hrdem", "city20")
    )
    verify_source_roles(federal, municipal)
    with pytest.raises(ValueError, match="city20"):
        verify_source_roles(federal, federal)
    with pytest.raises(ValueError, match="hrdem"):
        verify_source_roles(municipal, federal)
