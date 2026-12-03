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


def test_paint_lands_on_exactly_its_cells_and_nowhere_else() -> None:
    data = run_case("splat", query="fixture=disk&view=id", viewport=(720, 480))
    assert data["backend"] == "webgl2"
    assert data["strayPixels"] == 0, data  # no other class colour anywhere
    # Screen centre is local (3 m, 2 m); 100 px/m, north up. A 1.0 m disk at (3, 2) is 316 cells
    # spanning E 2..4 m and N 1..3 m; a 0.3 m disk at (1, 3) is 6 x 6 cells spanning E 0.7..1.3 m, N 2.7..3.3 m.
    # A one-cell shift, a flipped row order or swapped axes moves these boxes.
    lawn, gravel = data["lawn"], data["gravel"]
    assert lawn["count"] == 316 * 100, lawn
    assert (lawn["x0"], lawn["x1"], lawn["y0"], lawn["y1"]) == (260, 459, 140, 339), lawn
    assert (gravel["x0"], gravel["x1"], gravel["y0"], gravel["y1"]) == (130, 189, 110, 169), gravel
    assert 0 < gravel["count"] <= 3600, gravel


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
    assert cell_px == 20
    # The derived slope crosses 20 % exactly at the fold (x = 2.9 m, px 290); allow 2 px for the edge.
    for px, value in enumerate(cols):
        if abs(px - fold) <= 2:
            continue
        expected = 1.0 if px > fold else 0.0
        assert value == expected, (px, value, fold)
