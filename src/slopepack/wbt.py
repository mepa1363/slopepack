"""WhiteboxTools wrapper: D-infinity flow direction and accumulation. See docs/adr/0004.

The `whitebox` package downloads the pre-compiled binary on first use. We pin its version and
its sha256 per platform, and refuse to run a different binary.
"""

import atexit
import hashlib
import platform
import shutil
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


def binary_path() -> Path:
    import whitebox

    return Path(whitebox.__file__).resolve().parent / "whitebox_tools"


_PRIVATE_DIR: Path | None = None


def _private_verified_copy(exe: Path) -> Path:
    """Hash the binary's bytes against the pin, then run a private copy of those same bytes,
    so a file swapped after the check cannot be the one that runs."""
    global _PRIVATE_DIR
    pinned = PINNED_SHA256.get(platform_key())
    if pinned is None:
        raise WbtError(f"no pinned sha256 for {platform_key()}; refusing to run {exe}")
    data = exe.read_bytes()
    actual = hashlib.sha256(data).hexdigest()
    if actual != pinned:
        raise WbtError(f"whitebox_tools sha256 {actual} does not match the pinned {pinned}")
    if _PRIVATE_DIR is None or not (_PRIVATE_DIR / "whitebox_tools").exists():
        d = Path(tempfile.mkdtemp(prefix="slopepack-wbt-"))  # mode 0700
        atexit.register(shutil.rmtree, d, ignore_errors=True)
        copy = d / "whitebox_tools"
        copy.write_bytes(data)
        copy.chmod(0o700)
        _PRIVATE_DIR = d  # only once the copy is complete
    return _PRIVATE_DIR


def fetch() -> None:
    """Download the binary (the only network use) and verify it. Run once: CI does."""
    import whitebox

    whitebox.WhiteboxTools()  # its constructor downloads the binary if missing
    get_wbt()  # hashes it against the pin and runs it once
    print(f"whitebox_tools verified at {binary_path()}")


def get_wbt():  # noqa: ANN201
    """A verified WhiteboxTools handle. Never downloads: run `python -m slopepack.wbt fetch`.

    The constructor cannot download because we require the binary to exist first. The copy we
    run is the one whose bytes were hashed (nothing runs before that, not even --version).
    """
    import whitebox

    exe = binary_path()
    if not exe.exists():
        raise WbtError(
            f"whitebox_tools not found at {exe}; run `uv run python -m slopepack.wbt fetch`"
        )
    wbt = whitebox.WhiteboxTools()  # does not run the binary
    wbt.set_whitebox_dir(str(_private_verified_copy(exe)))
    wbt.verbose = False  # set the attribute: set_verbose_mode() would run the binary
    if not wbt.version().startswith(f"WhiteboxTools {WBT_VERSION}"):
        raise WbtError(f"expected WhiteboxTools {WBT_VERSION}, got: {wbt.version()[:60]!r}")
    return wbt


def check_grid(
    got_transform: Affine, got_shape: tuple[int, int], transform: Affine, shape: tuple[int, int]
) -> None:
    if got_transform != transform or got_shape != shape:
        raise WbtError("WhiteboxTools changed the grid; refusing to use its output")


def d_inf_flow(
    z: np.ndarray, valid: np.ndarray, transform: Affine
) -> tuple[np.ndarray, np.ndarray]:
    """D-infinity flow direction (degrees clockwise from north, -1 = no downslope neighbour)
    and accumulation (contributing area in m^2, own cell included) for the valid cells.

    Invalid cells are nodata in the input; flow into them is lost (they act as sinks) and they
    are nodata in both outputs. Pits are not filled: ponding is information.
    """
    wbt = get_wbt()
    log: list[str] = []
    with tempfile.TemporaryDirectory() as d:
        dem, ptr, acc = (Path(d) / n for n in ("dem.tif", "ptr.tif", "acc.tif"))
        write_raster(dem, np.where(valid, z, NODATA), transform, "float32", NODATA)
        wbt.d_inf_pointer(str(dem), str(ptr), callback=log.append)
        wbt.d_inf_flow_accumulation(str(dem), str(acc), out_type="ca", callback=log.append)
        for out in (ptr, acc):
            if not out.exists():
                raise WbtError(f"WhiteboxTools produced no {out.name}: {' '.join(log)[-300:]}")
        with rasterio.open(ptr) as p, rasterio.open(acc) as a:
            check_grid(p.transform, p.shape, transform, z.shape)
            check_grid(a.transform, a.shape, transform, z.shape)
            direction, area = p.read(1).astype("float64"), a.read(1).astype("float64")
            nd_p, nd_a = p.nodata, a.nodata
    direction[~valid | (direction == nd_p)] = np.nan
    area[~valid | (area == nd_a)] = np.nan
    return direction, area


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["fetch"]:
        fetch()
    else:
        raise SystemExit("usage: python -m slopepack.wbt fetch")
