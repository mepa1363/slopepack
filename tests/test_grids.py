import os
from pathlib import Path

import httpx
import numpy as np
import pytest

from slopepack import grids
from slopepack.geodesy import cgvd28_to_cgvd2013

HAVE_GRIDS = all((grids.cache_dir() / n).exists() for n in grids.PINNED_SHA256)
needs_grids = pytest.mark.skipif(not HAVE_GRIDS, reason="run `python -m slopepack.grids fetch`")
if not HAVE_GRIDS and os.environ.get("CI"):
    raise RuntimeError("CI must run `python -m slopepack.grids fetch` first")

LOT = (np.array([-12360.0]), np.array([5658898.0]))  # in EPSG:3776, inside the City DEM tile


@needs_grids
def test_conversion_at_the_test_lot_is_plus_15_9_cm() -> None:
    z = np.array([1185.0])
    dz = cgvd28_to_cgvd2013(*LOT, z) - z
    # snapshot of NRCan's grids at this point; CGVD2013 heights are higher than CGVD28 here
    assert dz[0] == pytest.approx(0.1592, abs=0.001)


@needs_grids
def test_shift_is_smooth_over_a_lot_and_the_height_does_not_matter() -> None:
    x = np.array([-12369.0, -12349.0, -12360.0, -12360.0])
    y = np.array([5658878.0, 5658918.0, 5658898.0, 5658898.0])
    z = np.array([1182.0, 1188.0, 1185.0, 900.0])
    dz = cgvd28_to_cgvd2013(x, y, z) - z
    assert np.ptp(dz) < 0.001


@needs_grids
def test_a_point_outside_the_grids_is_an_error() -> None:
    from pyproj.exceptions import ProjError

    # off the grids' coverage the height must not silently pass through unchanged
    with pytest.raises(ProjError, match="outside grid"):
        cgvd28_to_cgvd2013(np.array([0.0]), np.array([0.0]), np.array([100.0]), src_crs="EPSG:3776")


def test_use_refuses_when_a_grid_is_missing(tmp_path: Path) -> None:
    with pytest.raises(grids.GridError, match="not found"):
        grids.use(tmp_path)


def test_use_refuses_a_changed_grid(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in grids.PINNED_SHA256:
        (tmp_path / name).write_bytes(b"not the real grid")
    with pytest.raises(grids.GridError, match="pinned sha256"):
        grids.use(tmp_path)


def test_conversion_without_grids_is_an_error_not_a_zero_shift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SLOPEPACK_PROJ_DIR", str(tmp_path))
    with pytest.raises(grids.GridError):
        cgvd28_to_cgvd2013(*LOT, np.array([1185.0]))


def test_fetch_downloads_verifies_and_pins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import hashlib

    body = b"grid bytes"
    digest = hashlib.sha256(body).hexdigest()
    monkeypatch.setattr(grids, "PINNED_SHA256", {"a.tif": digest})
    seen: list[str] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(str(r.url))
        return httpx.Response(200, content=body)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert grids.fetch(client, tmp_path) == {"a.tif": digest}
    assert seen == ["https://cdn.proj.org/a.tif"]
    grids.fetch(client, tmp_path)  # second run does not download again
    assert len(seen) == 1
    monkeypatch.setattr(grids, "PINNED_SHA256", {"a.tif": "0" * 64})
    with pytest.raises(grids.GridError, match="does not match"):
        grids.fetch(client, tmp_path)
    assert not (tmp_path / "a.tif").exists()  # a bad file is removed, not kept
