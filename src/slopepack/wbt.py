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
from heapq import heappop, heappush
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from affine import Affine
from scipy import ndimage, sparse
from scipy.sparse.linalg import spsolve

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
    # Set the attribute (set_verbose_mode() would run the binary). With verbose on, the tool's
    # messages reach our callbacks (kept in the error if a call fails); nothing is printed.
    wbt.verbose = True
    if not wbt.version().startswith(f"WhiteboxTools {WBT_VERSION}"):
        raise WbtError(f"expected WhiteboxTools {WBT_VERSION}, got: {wbt.version()[:60]!r}")
    return wbt


def _wait_for_output(path: Path, timeout_s: float = 20.0) -> bool:
    """True once the file exists with a stable, non-zero size."""
    deadline = time.monotonic() + timeout_s
    last = -1
    while time.monotonic() < deadline:
        size = path.stat().st_size if path.exists() else 0
        if size > 0 and size == last:
            return True
        last = size
        time.sleep(0.05)
    return False


RETRIES: list[str] = []  # one entry per retried call; derive reports them in its notes


def _run(call: Any, out: Path, what: str, attempts: int = 3) -> None:
    """Run a WhiteboxTools call until its output exists.

    The tool sometimes panics internally (seen: fill_depressions.rs "Error unwrapping 'output'",
    about 1 run in 10) while the call still returns 0, so the only test is that the output file
    exists. Each retry is recorded in ``RETRIES``. The tool's log is in the error if all fail.
    """
    log: list[str] = []
    for attempt in range(1, attempts + 1):
        out.unlink(missing_ok=True)
        log.clear()
        call(log.append)
        if _wait_for_output(out, timeout_s=3.0):
            if attempt > 1:
                RETRIES.append(f"{what} needed {attempt} attempts")
            return
    raise WbtError(
        f"WhiteboxTools {what} produced no output after {attempts} tries: {' | '.join(log)[-400:]}"
    )


def check_grid(
    got_transform: Affine, got_shape: tuple[int, int], transform: Affine, shape: tuple[int, int]
) -> None:
    if got_transform != transform or got_shape != shape:
        raise WbtError("WhiteboxTools changed the grid; refusing to use its output")


def _local_heights(z: np.ndarray, valid: np.ndarray) -> tuple[np.ndarray, float]:
    """Heights relative to the lowest valid cell. float32 has a step of 1.2e-4 m at 1050 m, which
    would round away the small gradients flow routing needs; slope and depth do not change."""
    base = float(np.nanmin(np.where(valid, z, np.nan)))
    return np.where(valid, z - base, NODATA), base


def priority_flood_fill(z: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Depression filling (Barnes' priority flood, 8-connected), in float64.

    Valid cells on the grid edge or next to an invalid cell are outlets (water leaves there).
    Cells are visited from the lowest outlet upward; each cell's filled height is the higher of
    its own height and the level it was reached from. Returns the filled heights (invalid cells
    are NaN). Replaces WhiteboxTools' FillDepressions, which panics intermittently.
    """
    h, w = z.shape
    filled = np.where(valid, z, np.nan).astype("float64")
    seen = np.zeros(z.shape, dtype=bool)
    heap: list[tuple[float, int, int]] = []
    pad = np.pad(valid, 1, constant_values=False)
    next_to_invalid = np.zeros(z.shape, dtype=bool)
    for dr in (0, 1, 2):
        for dc in (0, 1, 2):
            next_to_invalid |= ~pad[dr : dr + h, dc : dc + w]
    for r, c in zip(*np.nonzero(valid & next_to_invalid), strict=True):
        seen[r, c] = True
        heappush(heap, (float(filled[r, c]), int(r), int(c)))
    while heap:
        level, r, c = heappop(heap)
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                nr, nc = r + dr, c + dc
                if 0 <= nr < h and 0 <= nc < w and valid[nr, nc] and not seen[nr, nc]:
                    seen[nr, nc] = True
                    filled[nr, nc] = max(float(z[nr, nc]), level)
                    heappush(heap, (float(filled[nr, nc]), nr, nc))
    return filled


def condition_for_flow(
    z: np.ndarray, valid: np.ndarray, transform: Affine, max_depth_m: float
) -> tuple[np.ndarray, np.ndarray]:
    """Replace noise-level pits so they do not cut the flow; keep real depressions.

    A depression filler (``priority_flood_fill``) finds each 8-connected depression and its
    depth. A region is noise if its deepest cell is at most ``max_depth_m / sqrt(cells)``
    (independent errors average down over the region). Those cells are replaced by a harmonic
    interpolation of their surroundings, which keeps a gradient. Deeper regions and invalid cells
    are unchanged. Returns (conditioned heights, mask of changed cells). The pack's heights are
    never changed: the array is used for flow only. ``transform`` is unused (kept for symmetry
    with ``d_inf_flow``).
    """
    filled = priority_flood_fill(z, valid)
    depth = np.where(valid, filled - z, 0.0)
    depth[~np.isfinite(depth)] = 0.0
    pit = depth > 1e-4  # ignore float noise below 0.1 mm
    none = np.zeros(z.shape, dtype=bool)
    if not pit.any():
        return z.copy(), none
    labels, n = ndimage.label(pit, structure=np.ones((3, 3)))
    idx = np.arange(1, n + 1)
    deepest = np.concatenate([[0.0], ndimage.maximum(depth, labels, idx)])
    size = np.concatenate([[1.0], ndimage.sum(pit, labels, idx)])
    shallow = pit & (deepest[labels] <= max_depth_m / np.sqrt(size[labels]))
    if not shallow.any():
        return z.copy(), none
    return _relax(z, shallow, valid), shallow


def _relax(z: np.ndarray, free: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Set the free cells to the harmonic interpolation of their surroundings.

    Each free cell equals the mean of its valid 8-neighbours (free ones are unknowns, the rest
    fixed): a sparse linear system, solved exactly. Filling a pit to its spill level instead leaves
    a flat cell that D-infinity cannot route through. Cells outside ``free`` never change.
    """
    out = z.copy()
    rows, cols = np.nonzero(free)
    index = -np.ones(z.shape, dtype=int)
    index[rows, cols] = np.arange(rows.size)
    h, w = z.shape
    ok = valid & np.isfinite(z)
    data, ri, ci = [], [], []
    rhs = np.zeros(rows.size)
    for k, (r, c) in enumerate(zip(rows, cols, strict=True)):
        count = 0
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                rr, cc = r + dr, c + dc
                if (dr == 0 and dc == 0) or not (0 <= rr < h and 0 <= cc < w) or not ok[rr, cc]:
                    continue
                count += 1
                if free[rr, cc]:
                    data.append(-1.0)
                    ri.append(k)
                    ci.append(index[rr, cc])
                else:
                    rhs[k] += z[rr, cc]
        data.append(float(max(count, 1)))
        ri.append(k)
        ci.append(k)
    a = sparse.coo_matrix((data, (ri, ci)), shape=(rows.size, rows.size)).tocsc()
    out[rows, cols] = spsolve(a, rhs)
    return out


def count_new_pits(
    before: np.ndarray, after: np.ndarray, valid: np.ndarray, near: np.ndarray
) -> int:
    """Cells near the changed region that had a lower neighbour before and have none now."""

    def has_lower(arr: np.ndarray) -> np.ndarray:
        pad = np.pad(arr, 1, constant_values=np.inf)
        lower = np.zeros(arr.shape, dtype=bool)
        for dr in (0, 1, 2):
            for dc in (0, 1, 2):
                if dr == 1 and dc == 1:
                    continue
                lower |= pad[dr : dr + arr.shape[0], dc : dc + arr.shape[1]] < arr - 1e-9
        return lower

    zone = ndimage.binary_dilation(near, structure=np.ones((3, 3))) & valid
    return int((has_lower(before) & ~has_lower(after) & zone).sum())


def d_inf_flow(
    z: np.ndarray, valid: np.ndarray, transform: Affine
) -> tuple[np.ndarray, np.ndarray]:
    """D-infinity flow direction (degrees clockwise from north, -1 = no downslope neighbour)
    and accumulation (contributing area in m^2, own cell included) for the valid cells.

    Invalid cells are nodata in the input; flow into them is lost (they act as sinks) and they
    are nodata in both outputs. The caller decides about pits (see ``condition_for_flow``).
    """
    wbt = get_wbt()
    rel, _ = _local_heights(z, valid)
    with tempfile.TemporaryDirectory() as d:
        dem, ptr, acc = (Path(d) / n for n in ("dem.tif", "ptr.tif", "acc.tif"))
        write_raster(dem, rel, transform, "float32", NODATA)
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
