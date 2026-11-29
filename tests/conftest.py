"""Synthetic fixtures with exact answers: a ramp DEM in EPSG:3979 and a matching lot."""

import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
from pyproj import Transformer
from rasterio.transform import from_origin

from slopepack.project import LotPaths, ProjectConfig

# Parcel: 30 m x 40 m box in EPSG:2955, footprint 10 m x 10 m inside it.
PARCEL = (705_000.0, 5_659_000.0, 705_030.0, 5_659_040.0)
FOOTPRINT = (705_010.0, 5_659_010.0, 705_020.0, 5_659_020.0)
RAMP_BASE, RAMP_DX, RAMP_DY = 1000.0, 0.5, 0.25  # z = base + dx*col + dy*row
NODATA = -32767.0


def box(b: tuple[float, float, float, float]) -> dict:
    x0, y0, x1, y1 = b
    return {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}


def make_ramp_cog(
    path: Path, hole: bool = False, hole_all: bool = False, crs: str = "EPSG:3979"
) -> tuple[float, float]:
    """1 m ramp raster in EPSG:3979 covering the parcel with margin. Returns (west, north)."""
    t = Transformer.from_crs("EPSG:2955", "EPSG:3979", always_xy=True)
    x0, y0, x1, y1 = t.transform_bounds(*PARCEL)
    west, north = float(int(x0) - 200), float(int(y1) + 200)
    width, height = int(x1 - x0) + 400, int(y1 - y0) + 400
    cols, rows = np.meshgrid(np.arange(width), np.arange(height))
    data = (RAMP_BASE + RAMP_DX * cols + RAMP_DY * rows).astype("float32")
    if hole or hole_all:
        data[:, : width // 2] = NODATA
    if hole_all:
        data[:] = NODATA
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=width,
        height=height,
        count=1,
        dtype="float32",
        crs=crs,
        transform=from_origin(west, north, 1.0, 1.0),
        nodata=NODATA,
    ) as dst:
        dst.write(data, 1)
    return west, north


@pytest.fixture
def lot(tmp_path: Path) -> LotPaths:
    lp = LotPaths(tmp_path / "lot-001")
    lp.ensure()
    ProjectConfig(name="lot-001", address="123 EXAMPLE ST SW").save(lp.project_yaml)
    prov = {
        "source": "City of Calgary (synthetic)",
        "method": "synthetic",
        "acquired": "2026-01-01",
        "status": "measured",
        "sigma_h_m": 2.0,
        "sigma_from": "assumed",
        "dims": 2,
    }
    site = {
        "name": "lot-001",
        "crs": "EPSG:2955",
        "address": {
            "matched": "123 EXAMPLE ST SW",
            "geometry": {"type": "Point", "coordinates": [0, 0]},
        },
        "parcel": {"roll_number": "000000001", "geometry": box(PARCEL)},
        "footprints": [{"kind": "house", "area_m2": 100.0, "geometry": box(FOOTPRINT)}],
        "dls": {"status": "unknown", "reason": "synthetic"},
        "provenance": {"address": prov, "parcel": prov, "footprints": prov},
    }
    (lp.work / "site.json").write_text(json.dumps(site))
    return lp


def make_plane_lot(lot: LotPaths, a: float, b: float, cxy: float = 0.0) -> None:
    """Run clip on a synthetic EPSG:2955 plane z = 1000 + a*(x-705000) + b*(y-5659000).

    The raw raster is on the integer metre grid, so the clipped DEM holds the plane exactly at
    cell centres. The footprint (10 x 10 m) makes inferred cells, as in a real lot.
    """
    from slopepack.steps.clip import clip

    item = "NRCAN-Plane_utm11_2020-1m"
    x0, y0, w, h = 704_900, 5_659_150, 250, 250
    cols, rows = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
    dx, dy = x0 + cols - 705_000, y0 - rows - 5_659_000
    z = (1000.0 + a * dx + b * dy + cxy * dx * dy).astype("float32")  # cxy: a bilinear cross term
    raw = lot.raw / "dem" / f"{item}-dtm.tif"
    raw.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        raw, "w", driver="GTiff", width=w, height=h, count=1, dtype="float32",
        crs="EPSG:2955", transform=from_origin(x0, y0, 1, 1), nodata=NODATA,
    ) as d:  # fmt: skip
        d.write(z, 1)
    doc = {
        "vertical_datum": "CGVD2013",
        "selected": {
            "id": item,
            "acquired": "2020-10-08",
            "resolution_m": 1.0,
            "epsg": 2955,
            "raw_file": f"raw/dem/{item}-dtm.tif",
        },
    }
    (lot.work / "dem_sources.json").write_text(json.dumps(doc))
    clip(lot)


# --- clean-checkout guard -------------------------------------------------------------------
# CI sets SLOPEPACK_STRICT_TESTS=1: a skipped test then fails, except tests that need an
# explicitly optional tool (their skip reason contains "optional"). Locally, a missing
# WhiteboxTools binary or vertical grid is announced in the header instead of failing 90 tests.
import os  # noqa: E402


def _strict() -> bool:
    return os.environ.get("SLOPEPACK_STRICT_TESTS") == "1"


def _missing_tools() -> list[str]:
    from slopepack import grids, wbt

    missing = []
    if not wbt.binary_path().exists():
        missing.append("WhiteboxTools missing: run `uv run python -m slopepack.wbt fetch`")
    if not all((grids.cache_dir() / n).exists() for n in grids.PINNED_SHA256):
        missing.append("Vertical grids missing: run `uv run python -m slopepack.grids fetch`")
    return missing


def pytest_report_header(config: pytest.Config) -> list[str]:
    return [f"slopepack: {m}" for m in _missing_tools()]


def pytest_sessionstart(session: pytest.Session) -> None:
    if _strict() and (missing := _missing_tools()):
        raise pytest.UsageError("; ".join(missing))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    outcome = yield
    rep = outcome.get_result()
    if not (_strict() and rep.skipped):
        return
    reason = str(rep.longrepr[-1]) if isinstance(rep.longrepr, tuple) else str(rep.longrepr)
    if "optional" in reason.lower():
        return
    rep.outcome = "failed"
    rep.longrepr = f"Skipped in strict mode (SLOPEPACK_STRICT_TESTS=1): {reason}"
