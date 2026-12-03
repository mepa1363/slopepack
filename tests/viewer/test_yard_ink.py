"""M2-11e: the ink outline pass. Edges come from depth, normal and object-ID buffers; the line is
seeded-wobbled but fixed for a still camera. The fixture has only smooth shapes, so every edge is
also an ID edge and the ID buffer is the reference."""

import numpy as np
import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def _within(mask: np.ndarray, r: float) -> np.ndarray:
    """Pixels within `r` px of any True pixel in `mask`."""
    out = np.zeros_like(mask)
    h, w = mask.shape
    k = int(np.ceil(r))
    for dy in range(-k, k + 1):
        for dx in range(-k, k + 1):
            if dx * dx + dy * dy <= r * r:
                shifted = np.zeros_like(mask)
                ys, xs = slice(max(dy, 0), h + min(dy, 0)), slice(max(dx, 0), w + min(dx, 0))
                ys0, xs0 = slice(max(-dy, 0), h + min(-dy, 0)), slice(max(-dx, 0), w + min(-dx, 0))
                shifted[ys, xs] = mask[ys0, xs0]
                out |= shifted
    return out


def _id_edges(ident: np.ndarray) -> np.ndarray:
    edge = np.zeros(ident.shape, dtype=bool)
    edge[:, :-1] |= ident[:, :-1] != ident[:, 1:]
    edge[:-1, :] |= ident[:-1, :] != ident[1:, :]
    return edge


@pytest.mark.parametrize("tier", ["medium", "low"])
def test_every_ink_pixel_lies_within_two_and_a_half_pixels_of_an_id_edge(tier: str) -> None:
    data = run_case("ink", query=f"tier={tier}", viewport=(400, 300))
    w, h = data["width"], data["height"]
    ident = np.array(data["id"]).reshape(h, w)
    ink = np.array(data["ink"]).reshape(h, w) > 127
    assert len(np.unique(ident)) >= 3, "ground and both spheres must have their own ID"
    edges = _id_edges(ident)
    assert edges.sum() > 400 and ink.sum() > 400, "edges and ink must exist"
    assert not (ink & ~_within(edges, 2.5)).any(), "ink away from any edge"


@pytest.mark.parametrize("tier", ["medium", "low"])
def test_every_id_edge_has_ink_beside_it(tier: str) -> None:
    data = run_case("ink", query=f"tier={tier}", viewport=(400, 300))
    w, h = data["width"], data["height"]
    ident = np.array(data["id"]).reshape(h, w)
    ink = np.array(data["ink"]).reshape(h, w) > 127
    edges = _id_edges(ident)
    covered = _within(ink, 2.5)
    assert covered[edges].mean() > 0.98, "an object outline is missing"


@pytest.mark.parametrize("tier", ["medium", "low"])
def test_two_renders_with_a_still_camera_are_byte_identical(tier: str) -> None:
    data = run_case("ink", query=f"tier={tier}", viewport=(400, 300))
    assert data["identical"] is True


def test_the_line_is_in_ink() -> None:
    data = run_case("ink", viewport=(400, 300))
    w, h = data["width"], data["height"]
    ink = (
        np.array(data["ink"]).reshape(h, w) > 200
    )  # full coverage only (half-covered pixels are lighter)
    final = np.array(data["final"]).reshape(h, w)
    assert ink.sum() > 400
    assert np.abs(final[ink].astype(int) - 0x23).mean() < 30, "ink pixels are --ink"


def test_the_wobble_moves_the_line_and_a_zero_wobble_does_not() -> None:
    wobbled = run_case("ink", viewport=(400, 300))
    straight = run_case("ink", query="wobble=0", viewport=(400, 300))
    w, h = wobbled["width"], wobbled["height"]
    ident = np.array(wobbled["id"]).reshape(h, w)
    a = np.array(wobbled["ink"]).reshape(h, w) > 200
    b = np.array(straight["ink"]).reshape(h, w) > 200
    edges = _id_edges(ident)
    # With no wobble the line sits on the edge (within the one pixel the two-sided compare adds).
    assert not (b & ~_within(edges, 1.5)).any(), "the straight line leaves the edge"
    # With the wobble part of the line is displaced, by at most about 1.5 px.
    assert (a ^ b).sum() > 0.1 * b.sum(), "the wobble changed nothing"
    assert not (a & ~_within(edges, 2.5)).any()


def test_a_depth_step_alone_draws_ink() -> None:
    """Two quads share ID, colour and normal: only depth tells them apart (the camera's near and far matter)."""
    data = run_case("ink", query="what=depth", viewport=(400, 300))
    w, h = data["width"], data["height"]
    ident = np.array(data["id"]).reshape(h, w)
    ink = np.array(data["ink"]).reshape(h, w) > 200
    assert len(np.unique(ident)) <= 3, "the quads share one ID"
    off_id_edges = ink & ~_within(_id_edges(ident), 2.5)
    assert off_id_edges.sum() > 100, "no ink at the depth step"
