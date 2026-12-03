"""M3-10: the browser overlay constants are the engine's (terrain.py), so previews cannot drift."""

import re
from pathlib import Path

from slopepack import terrain

SRC = (Path(__file__).resolve().parents[2] / "viewer/src/yard/kernel/overlays.ts").read_text()


def test_contour_intervals_and_aspect_k_match_terrain() -> None:
    intervals = re.search(r"CONTOUR_INTERVALS_M: readonly number\[\] = \[([^\]]*)\]", SRC)
    assert intervals is not None
    assert tuple(float(v) for v in intervals.group(1).split(",")) == terrain.CONTOUR_INTERVALS_M
    k = re.search(r"export const ASPECT_K = ([0-9.]+)", SRC)
    assert k is not None and float(k.group(1)) == terrain.ASPECT_K


def test_slope_sigma_formula_is_the_engines() -> None:
    assert "((100 * Math.sqrt(12)) / 8) * (sigmaV / cell)" in SRC
    assert terrain.slope_sigma_pct(0.15, 0.2) == 100 * 12**0.5 / 8 * 0.15 / 0.2
