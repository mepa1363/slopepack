"""M7 D17: the Make it real pass capture.

A deck 10 m away over the centre and a fence 13 m away over the top of the view: the id pass, the
axial depth in metres and the row order (top-first) are exact. Forced WebGL 2; the WebGPU readback
order and float targets on devices stay `unknown` (docs/verification/yard-m7.md).
"""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def test_ids_depth_and_row_order_are_exact() -> None:
    data = run_case("passes", viewport=(400, 300))
    assert data["length"] == [1024 * 768, 1024 * 768]
    assert data["centre"]["id"] == 1
    assert data["centre"]["depth"] == pytest.approx(10.0, abs=1e-4)
    assert data["top"]["id"] == 2, "the fence is at the top: rows must be top-first"
    assert data["top"]["depth"] == pytest.approx(13.0, abs=1e-4)
    assert data["corner"]["id"] == 0  # the ground is not an object
    assert data["objects"] == [
        {"id": "deck:1", "kind": "deck", "code": 1},
        {"id": "fence:2", "kind": "fence", "code": 2},
    ]
    assert data["camera"]["eye"] == [0, -10, 0]


def test_the_pictures_are_the_engine_size_and_sRGB_right() -> None:
    data = run_case("passes", viewport=(400, 300))
    for name in ("rgb", "clay"):
        assert (data[name]["w"], data[name]["h"]) == (1024, 768)
    # A mid-grey Basic material (sRGB 128) at the centre: linear output would read about 55.
    assert data["rgb"]["centre"][0] == pytest.approx(128, abs=3)


def test_displaced_ground_is_drawn_at_its_displaced_height() -> None:
    # The plane's geometry is flat at y = -3 and `positionNode` lifts it to y = -2. At pixel row 700
    # the ray from the camera (y = 0) meets it at a depth the flat plane would not give.
    import math

    data = run_case("passes", viewport=(400, 300))
    assert data["ground"]["id"] == 0
    row = 700
    v = (1 - 2 * (row + 0.5) / 768) * math.tan(math.radians(25))  # tan of the ray below the axis
    assert v < 0
    expected = -2 / v  # axial depth where y = v * depth reaches -2
    assert data["ground"]["depth"] == pytest.approx(
        expected, abs=5e-3
    )  # the flat plane would give 7.8
