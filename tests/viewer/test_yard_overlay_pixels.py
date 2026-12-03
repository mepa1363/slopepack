"""M3-10: the terrain overlay is unlit, so its rendered pixels equal the palette (±3 per channel).

Software GL, WebGL 2: this checks colour mapping, not hardware speed.
"""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def near(a: list[int], b: list[int], tol: int = 3) -> bool:
    return all(abs(x - y) <= tol for x, y in zip(a, b, strict=True))


def test_overlay_pixels_equal_the_palette_and_clearing_restores_the_ground() -> None:
    data = run_case("overlay", viewport=(480, 480))
    assert data["backend"] == "webgl2"
    assert near(data["left"], data["expectLeft"]), data
    assert near(data["right"], data["expectRight"]), data
    assert not near(data["cleared"], data["expectLeft"], 20), data
    assert near(data["before"], data["cleared"], 2), data


def test_the_overlay_is_not_shifted_by_half_a_cell() -> None:
    """Cell 10 spans east 9.5-10.5: the slope colour ends at 10.5, the fill colour starts there."""
    data = run_case("overlay", viewport=(480, 480))
    assert near(data["edgeIn"], data["expectLeft"]), data
    assert near(data["edgeOut"], data["expectRight"]), data
