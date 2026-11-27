"""WhiteboxTools wrapper: D-infinity flow direction and accumulation. See docs/adr/0004.

The `whitebox` package downloads the pre-compiled binary on first use. We pin its version and
its sha256 per platform, and refuse to run a different binary.
"""

import atexit
import hashlib
import platform
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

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
    # Set the attribute (set_verbose_mode() would run the binary). Verbose mode makes each tool call
    # run to completion before returning; with it off, WhiteboxTools starts a background process and
    # returns at once, so the output file may not exist yet (seen as intermittent missing outputs).
    # Our callbacks collect the messages, so nothing is printed.
    wbt.verbose = True
    if not wbt.version().startswith(f"WhiteboxTools {WBT_VERSION}"):
        raise WbtError(f"expected WhiteboxTools {WBT_VERSION}, got: {wbt.version()[:60]!r}")
    return wbt


def _wait_for_output(path: Path, timeout_s: float = 20.0) -> bool:
    """True once the file exists with a stable, non-zero size. The tool call can return before
    its output is complete (seen intermittently on the first call of a process)."""
    deadline = time.monotonic() + timeout_s
    last = -1
    while time.monotonic() < deadline:
        size = path.stat().st_size if path.exists() else 0
        if size > 0 and size == last:
            return True
        last = size
        time.sleep(0.05)
    return False


def _run(call: Any, out: Path, what: str, attempts: int = 3) -> None:
    """Run a WhiteboxTools call until its output exists. The tool sometimes panics internally
    (seen: fill_depressions.rs "Error unwrapping 'output'", about 1 run in 10); a retry works.
    The tool's log goes into the error if every attempt fails."""
    log: list[str] = []
    for _ in range(attempts):
        out.unlink(missing_ok=True)
        log.clear()
        call(log.append)
        if _wait_for_output(out, timeout_s=3.0):
            return
    raise WbtError(
        f"WhiteboxTools {what} produced no output after {attempts} tries: {' | '.join(log)[-400:]}"
    )


def check_grid(
    got_transform: Affine, got_shape: tuple[int, int], transform: Affine, shape: tuple[int, int]
) -> None:
    if got_transform != transform or got_shape != shape:
        raise WbtError("WhiteboxTools changed the grid; refusing to use its output")


def condition_for_flow(
    z: np.ndarray, valid: np.ndarray, transform: Affine, max_depth_m: float
) -> np.ndarray:
    """Fill pits whose depth is within the noise, so they do not cut the flow; keep real ones.

    WhiteboxTools fills every depression; we copy its result only into connected regions whose
    deepest cell is at most ``max_depth_m`` below its spill level. Deeper pits (ponding) and
    all invalid cells keep their original values. Heights in the pack are never changed: this
    array is used for flow only.
    """
    wbt = get_wbt()
    with tempfile.TemporaryDirectory() as d:
        dem, out = Path(d) / "dem.tif", Path(d) / "filled.tif"
        write_raster(dem, np.where(valid, z, NODATA), transform, "float32", NODATA)
        _run(
            lambda cb: wbt.fill_depressions(str(dem), str(out), fix_flats=True, callback=cb),
            out,
            "fill_depressions",
        )
        with rasterio.open(out) as f:
            check_grid(f.transform, f.shape, transform, z.shape)
            filled = f.read(1).astype("float64")
            nd = f.nodata
    filled[~valid | (filled == nd)] = np.nan
    # the tool works in float32: compare in float32 and ignore differences below 0.1 mm
    depth = np.where(valid & np.isfinite(filled), filled - z.astype("float32"), 0.0)
    pit = depth > 1e-4
    if not pit.any():
        return z.copy()
    from rasterio.features import rasterize, shapes

    regions = [
        (g, i + 1)
        for i, (g, _) in enumerate(shapes(pit.astype("uint8"), mask=pit, transform=transform))
    ]
    ids = rasterize(regions, out_shape=z.shape, transform=transform, dtype="int32")
    deepest = np.zeros(len(regions) + 1)
    np.maximum.at(deepest, ids[pit], depth[pit])
    shallow = pit & (deepest[ids] <= max_depth_m)
    out_z = z.copy()
    out_z[shallow] = filled[shallow]
    return _relax(out_z, shallow, valid)


def _relax(z: np.ndarray, free: np.ndarray, valid: np.ndarray, iterations: int = 200) -> np.ndarray:
    """Smooth the free cells toward the mean of their neighbours (harmonic interpolation).

    Filling a pit to its spill level leaves a flat cell, which D-infinity cannot route through
    (no direction), so the flow would stop there. A harmonic surface has no interior minimum and
    keeps a gradient across the filled cells. Cells outside ``free`` never change.
    """
    if not free.any():
        return z
    out = z.copy()
    ok = valid & np.isfinite(out)
    for _ in range(iterations):
        pad = np.pad(np.where(ok, out, 0.0), 1)
        cnt = np.pad(ok.astype("float64"), 1)
        total = np.zeros_like(out)
        n = np.zeros_like(out)
        for dr in (0, 1, 2):
            for dc in (0, 1, 2):
                if dr == 1 and dc == 1:
                    continue
                total += pad[dr : dr + out.shape[0], dc : dc + out.shape[1]]
                n += cnt[dr : dr + out.shape[0], dc : dc + out.shape[1]]
        mean = np.divide(total, n, out=out.copy(), where=n > 0)
        new = np.where(free, mean, out)
        if np.abs(new - out).max() < 1e-7:
            out = new
            break
        out = new
    return out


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
        _run(lambda cb: wbt.d_inf_pointer(str(dem), str(ptr), callback=cb), ptr, "d_inf_pointer")
        _run(
            lambda cb: wbt.d_inf_flow_accumulation(str(dem), str(acc), out_type="ca", callback=cb),
            acc,
            "d_inf_flow_accumulation",
        )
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
