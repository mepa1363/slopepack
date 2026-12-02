"""M2-10: the HUD shell lays out as UI guide §4 says, at phone and desktop sizes."""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def test_phone_verb_grid_sits_in_the_bottom_160_px_and_nothing_overflows() -> None:
    data = run_case("shell", viewport=(390, 844))
    w, h = data["viewport"]
    assert data["scrollWidth"] <= w, "horizontal overflow"
    assert data["rail"]["y"] >= h - 160 - 1 and data["rail"]["bottom"] <= h + 1
    assert all(v["y"] >= h - 160 - 1 and v["bottom"] <= h + 1 for v in data["verbs"])
    assert len(data["verbs"]) == 6
    assert data["header"]["y"] == 0 and data["header"]["bottom"] < h, "header is on screen"
    assert len({round(v["y"]) for v in data["verbs"]}) == 2, "a 2 x 3 grid has two rows"


def test_desktop_rail_is_a_76px_column_beside_the_stage() -> None:
    data = run_case("shell", viewport=(1280, 800))
    assert data["rail"]["w"] == 76 and data["rail"]["x"] < 100
    assert len({round(v["x"]) for v in data["verbs"]}) == 1, "one column"
    assert data["stage"]["x"] >= data["rail"]["x"] + 76 + 20, "the stage is beside the rail"
    assert abs(data["stage"]["y"] - data["rail"]["y"]) < 4, "level with the top of the rail"


@pytest.mark.parametrize("size", [(390, 844), (1280, 800)])
def test_targets_are_44px_and_one_option_and_one_verb_are_current(size: tuple[int, int]) -> None:
    data = run_case("shell", viewport=size)
    assert data["verbCount"] == 6 and data["smallest"] >= 44
    assert data["current"].startswith("A") and data["pressed"] == 1
