"""M2-11: dig and fill read equal in the ID pass, and two still renders are byte-identical."""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def test_dig_and_fill_regions_are_equal_in_area_in_the_id_pass() -> None:
    data = run_case("section", viewport=(700, 400))
    assert data["regions"] == [1, 1]
    assert data["digPx"] > 2000 and data["fillPx"] > 2000
    assert abs(data["digPx"] - data["fillPx"]) / data["digPx"] <= 0.01, data


def test_two_renders_of_a_still_camera_are_identical() -> None:
    # A flat fixture: this proves the page is deterministic, not that shading or outlines do not
    # shimmer (those are not built; see ADR 0029 M2-11 notes).
    data = run_case("section", viewport=(700, 400))
    assert data["digPx"] > 2000 and data["identical"] is True


def test_studio_lambert_objects_are_banded_under_studios_own_lights() -> None:
    """A Lambert sphere (massing, objects) under sun plus hemisphere fill shows 3 bands."""
    data = run_case("banded", query="what=sphere")
    assert data["distinctColours"] == 3, data["colours"]


def test_the_gpu_terrain_is_banded() -> None:
    """Curved ground under Studio's lights: at most 3 shades; the same ground smooth: many."""
    banded = run_case("banded", query="what=terrain")
    smooth = run_case("banded", query="what=terrain&lambert=1")
    assert 2 <= banded["distinctColours"] <= 3, banded["colours"]
    assert smooth["distinctColours"] > 12, smooth["colours"]
