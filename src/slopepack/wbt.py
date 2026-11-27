"""WhiteboxTools wrapper: D-infinity flow direction and accumulation. See docs/adr/0004.

The `whitebox` package downloads the pre-compiled binary on first use. We pin its version and
its sha256 per platform, and refuse to run a different binary.
"""

import hashlib
import platform
import tempfile
from pathlib import Path

import numpy as np
import rasterio
from affine import Affine

from slopepack.raster import NODATA, write_raster

WBT_VERSION = "v2.4.0"
# sha256 of the whitebox_tools executable the package downloads, per platform.
PINNED_SHA256 = {
    "darwin-arm64": "63ce77174e2abc32590df2b4868b6fb4123d8598a540290ef9669b2cb919647b",
    "linux-x86_64": "96bb47a9d1f0fe8a3cb46df524242c990eab9bc2ae1930e540e09328331172e4",
}


class WbtError(RuntimeError):
    """WhiteboxTools is missing, is not the pinned build, or failed."""


def platform_key() -> str:
    return f"{platform.system().lower()}-{platform.machine().lower()}"


def get_wbt():  # noqa: ANN201
    import whitebox

    wbt = whitebox.WhiteboxTools()
    wbt.set_verbose_mode(False)
    exe = Path(wbt.exe_path) / "whitebox_tools"
    if not exe.exists():
        raise WbtError(f"whitebox_tools binary not found at {exe}")
    # Verify before running anything: `version()` executes the binary.
    pinned = PINNED_SHA256.get(platform_key())
    if pinned is None:
        raise WbtError(f"no pinned sha256 for {platform_key()}; refusing to run {exe}")
    actual = hashlib.sha256(exe.read_bytes()).hexdigest()
    if actual != pinned:
        raise WbtError(f"whitebox_tools sha256 {actual} does not match the pinned {pinned}")
    if not wbt.version().startswith(f"WhiteboxTools {WBT_VERSION}"):
        raise WbtError(f"expected WhiteboxTools {WBT_VERSION}, got: {wbt.version()[:60]!r}")
    return wbt


def d_inf_flow(
    z: np.ndarray, valid: np.ndarray, transform: Affine
) -> tuple[np.ndarray, np.ndarray]:
    """D-infinity flow direction (degrees clockwise from north, -1 = no downslope neighbour)
    and accumulation (contributing area in m^2, own cell included) for the valid cells.

    Invalid cells are nodata in the input; flow into them is lost (they act as sinks) and they
    are nodata in both outputs. Pits are not filled: ponding is information.
    """
    wbt = get_wbt()
    with tempfile.TemporaryDirectory() as d:
        dem, ptr, acc = (Path(d) / n for n in ("dem.tif", "ptr.tif", "acc.tif"))
        write_raster(dem, np.where(valid, z, NODATA), transform, "float32", NODATA)
        if wbt.d_inf_pointer(str(dem), str(ptr)) != 0:
            raise WbtError("d_inf_pointer failed")
        if wbt.d_inf_flow_accumulation(str(dem), str(acc), out_type="ca") != 0:
            raise WbtError("d_inf_flow_accumulation failed")
        with rasterio.open(ptr) as p, rasterio.open(acc) as a:
            if p.transform != transform or a.transform != transform:
                raise WbtError("WhiteboxTools changed the grid; refusing to use its output")
            direction, area = p.read(1).astype("float64"), a.read(1).astype("float64")
            nd_p, nd_a = p.nodata, a.nodata
    direction[~valid | (direction == nd_p)] = np.nan
    area[~valid | (area == nd_a)] = np.nan
    return direction, area
