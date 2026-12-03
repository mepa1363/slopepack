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
