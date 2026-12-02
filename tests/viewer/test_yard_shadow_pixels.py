"""M2-05: the parcel-fitted shadow lands where the sun geometry puts it (WebGL 2, software GL).

A 2 m box on flat ground, sun due south at 45 degrees: the shadow of the top edge lands 2 m north of
the north face. Seen from straight above, the ground in that shadow is clearly darker than the
ground beyond it, on the sunny side, and to the east of the shadow's width.
"""

import pytest

from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def test_the_shadow_falls_north_of_the_box_and_nowhere_else() -> None:
    data = run_case("shadow", viewport=(720, 720))
    assert data["backend"] == "webgl2"
    lit = data["sunnySide"]
    assert lit > 60, data  # the clear colour is magenta (255): lit ground is shaded, never that
    assert data["inShadow"] < 0.6 * lit, data
    assert data["beyondShadow"] > 0.9 * lit, data
    assert data["sideOfShadow"] > 0.9 * lit, data
