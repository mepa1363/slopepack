"""M5-04: near-field grass on the lawn cells only (headless WebGL 2, software GL; no timing).

Ground is drawn by the splat `id` view (lawn red, the gravel square blue, unpainted black) and the
blades flat green, seen from straight above at 100 px/m. The east half of the lot is lawn with a
1 m gravel square in it; the west half is bare. The blade base is always inside a lawn cell, a tip
can lean past the cell edge by at most the blade reach, so no green pixel may lie farther than that
from a lawn cell: not in the gravel square, not on the west half.
"""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def test_blades_stand_on_lawn_cells_only() -> None:
    data = run_case("grass", query="view=id", viewport=(720, 480))
    assert data["backend"] == "webgl2"
    assert data["bladesPlaced"] == data["expectedBlades"] > 0, data
    assert data["greenPixels"] > 0, data
    assert data["farFromLawn"] == 0, data  # green pixels farther than the reach from any lawn cell
    assert data["inHoleCore"] == 0, (
        data
    )  # the middle of the gravel square, beyond the reach, is bare
    assert data["inWestHalf"] == 0, data


def test_the_blade_count_is_the_cap_times_the_lawn_fraction() -> None:
    data = run_case("grass", query="view=id&cap=2000", viewport=(720, 480))
    assert data["bladesPlaced"] == data["expectedBlades"], data
    assert abs(data["bladesPlaced"] - 2000 * data["lawnCells"] / data["diskCells"]) <= 1, data
