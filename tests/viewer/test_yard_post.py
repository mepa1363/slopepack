"""M2-06: the selection outline is the ID mask dilated by exactly 2 px (disc), pixel for pixel.

The mask view is the ID pass (selected objects flat white); the outline view is the GPU ring.
The CPU reference dilates the mask with a disc of radius 2 and removes the object.
Software GL (WebGL 2).
"""

import numpy as np
import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def _disc(r: int) -> list[tuple[int, int]]:
    return [
        (dx, dy) for dy in range(-r, r + 1) for dx in range(-r, r + 1) if dx * dx + dy * dy <= r * r
    ]


def _ring(mask: np.ndarray, r: int) -> np.ndarray:
    out = np.zeros_like(mask)
    h, w = mask.shape
    for dx, dy in _disc(r):
        shifted = np.zeros_like(mask)
        ys, xs = slice(max(dy, 0), h + min(dy, 0)), slice(max(dx, 0), w + min(dx, 0))
        ys0, xs0 = slice(max(-dy, 0), h + min(-dy, 0)), slice(max(-dx, 0), w + min(-dx, 0))
        shifted[ys, xs] = mask[ys0, xs0]
        out |= shifted
    return out & ~mask


@pytest.mark.parametrize("tier", ["medium", "low"])
def test_outline_is_the_mask_dilated_by_exactly_two_pixels(tier: str) -> None:
    data = run_case("post", query=f"tier={tier}", viewport=(320, 240))
    assert data["backend"] == "webgl2"
    w, h = data["width"], data["height"]
    mask = np.array(data["mask"]).reshape(h, w) > 127
    ring = np.array(data["outline"]).reshape(h, w) > 127
    assert mask.sum() > 500, "the selected box must be in view"
    expected = _ring(mask, 2)
    assert expected.sum() > 100
    assert (ring == expected).all(), f"{int((ring != expected).sum())} pixels differ"
    assert not (ring & mask).any(), "the outline never covers the object"


@pytest.mark.parametrize("tier", ["medium", "low"])
def test_the_final_image_draws_the_ring_in_ink_and_leaves_the_object_alone(tier: str) -> None:
    data = run_case("post", query=f"tier={tier}", viewport=(320, 240))
    w, h = data["width"], data["height"]
    ring = np.array(data["outline"]).reshape(h, w) > 127
    mask = np.array(data["mask"]).reshape(h, w) > 127
    final = np.array(data["final"]).reshape(h, w)  # red channel
    assert np.abs(final[ring].astype(int) - 0x23).max() <= 3, "ring pixels are --ink"
    assert (final[mask] > 0xC0).all(), "the selected object keeps its gold (red 0xE3)"
    assert ((final > 0xC0) & ~mask & ~ring).sum() > 0, "other pixels are untouched"
    # The mask covers the whole gold object: outside it the image is background (red 0xE7),
    # the green box (red <= 0x2F) or the ink ring, and never gold (red 200..228).
    outside = final[~mask & ~ring]
    assert not ((outside >= 200) & (outside <= 228)).any(), "gold pixels outside the mask"
