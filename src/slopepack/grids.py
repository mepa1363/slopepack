"""NRCan vertical-datum grids for PROJ. The one place that downloads them. See docs/adr/0006.

`fetch()` downloads the grids once into a cache folder and checks their sha256 against the pins.
`use()` verifies them and points PROJ at the folder; it never downloads. A missing or changed
grid is an error, never a silent fallback to a zero shift.
"""

import hashlib
import os
from pathlib import Path

import httpx
from pyproj import datadir

BASE_URL = "https://cdn.proj.org"
# CGVD28 -> CGVD2013(CGG2013a): the geoid grid and the CGVD28 (HT2) separation grid.
PINNED_SHA256: dict[str, str] = {
    "ca_nrc_CGG2013n83.tif": "9c3e31dceb26b999131d55d396c46af0b153489e3b42a4273f565d1bdefd059c",
    "ca_nrc_HT2_2010v70.tif": "5033fa377cb734a99a849b11bf6f8e99ec998b131224969f00f22f966456b773",
}  # taken from the first verified download, 2026-11-27 (trust on first use)


class GridError(RuntimeError):
    """A required grid is missing, changed, or could not be fetched."""


def cache_dir() -> Path:
    env = os.environ.get("SLOPEPACK_PROJ_DIR")
    return Path(env) if env else Path.home() / ".cache" / "slopepack" / "proj"


def _sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(client: httpx.Client | None = None, folder: Path | None = None) -> dict[str, str]:
    """Download missing grids and verify all of them. Returns name -> sha256."""
    folder = folder or cache_dir()
    folder.mkdir(parents=True, exist_ok=True)
    own = client is None
    client = client or httpx.Client(timeout=300, follow_redirects=True)
    try:
        out: dict[str, str] = {}
        for name, pinned in PINNED_SHA256.items():
            dest = folder / name
            if not dest.exists():
                r = client.get(f"{BASE_URL}/{name}")
                r.raise_for_status()
                tmp = dest.with_name(dest.name + ".tmp")
                tmp.write_bytes(r.content)
                tmp.replace(dest)
            digest = _sha256(dest)
            if pinned and digest != pinned:
                dest.unlink()
                raise GridError(f"{name}: sha256 {digest} does not match the pinned {pinned}")
            out[name] = digest
        return out
    finally:
        if own:
            client.close()


def use(folder: Path | None = None) -> Path:
    """Verify the grids and make PROJ look in the folder. Never downloads."""
    folder = folder or cache_dir()
    for name, pinned in PINNED_SHA256.items():
        path = folder / name
        if not path.exists():
            raise GridError(
                f"{name} not found in {folder}; run `uv run python -m slopepack.grids fetch`"
            )
        if pinned and _sha256(path) != pinned:
            raise GridError(f"{name} in {folder} does not match its pinned sha256")
    datadir.append_data_dir(str(folder))
    return folder


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["fetch"]:
        for n, h in fetch().items():
            print(f"{n}  {h}")
    else:
        raise SystemExit("usage: python -m slopepack.grids fetch")
