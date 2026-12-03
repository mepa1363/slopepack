"""M5-03: the ground paint splat on the GPU terrain (headless WebGL 2, software GL; no timing).

Disk: a 1.0 m paint disk, top-down orthographic at 100 px/m with the pixel grid aligned to the
0.10 m lattice, in the flat-colour `id` view: the lawn colour covers exactly 316 cells x 10 x 10 px.
Fold: terrain whose derived slope is 10 % on the west half and 30 % on the east half; the
`triplanar` view shows white where triplanar sampling is used. Away from the fold every column is
all 0 or all 1.
"""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def test_a_one_metre_disk_marks_exactly_its_cells() -> None:
    data = run_case("splat", query="fixture=disk&view=id", viewport=(720, 480))
    assert data["backend"] == "webgl2"
    assert data["lawnPixels"] == 316 * 100, data
    assert data["strayPixels"] == 0, data  # no other class colour anywhere


def test_unpainted_ground_keeps_the_slope_colour_in_the_final_view() -> None:
    data = run_case("splat", query="fixture=disk&view=final", viewport=(720, 480))
    assert data["paintedDiffers"] is True, data
    assert data["unpaintedSame"] is True, data


def test_triplanar_only_above_twenty_percent() -> None:
    data = run_case("splat", query="fixture=fold&view=triplanar", viewport=(720, 480))
    cols = data["columns"]  # fraction of white pixels per terrain column, west to east
    fold = data["foldPx"]
    cell_px = data["cellPx"]
    assert len(cols) > 0
    for px, value in enumerate(cols):
        if abs(px - fold) <= cell_px:
            continue
        expected = 1.0 if px > fold else 0.0
        assert value == expected, (px, value, fold)
