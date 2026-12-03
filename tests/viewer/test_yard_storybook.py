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


def test_section_face_dig_and_fill_hatch_regions_are_equal_in_the_id_pass() -> None:
    """z = 0.2*y with a 4 x 6 pad at level 1.0, cut through the pad's centre line (M2-11c)."""
    data = run_case("section3d", viewport=(700, 400), query="mode=id")
    assert data["digPx"] > 5000 and data["fillPx"] > 5000, data
    assert abs(data["digPx"] - data["fillPx"]) / data["digPx"] <= 0.01, data
    assert {"section-soil", "section-topsoil", "dig_hatch", "fill_hatch"} <= set(data["names"])


def test_hatch_stripes_are_a_fixed_share_of_the_dig_region() -> None:
    data = run_case("section3d", viewport=(1200, 300), query="mode=duty")
    stripe, total = data["line"], data["line"] + data["ground"]
    assert total > 100_000, data
    assert abs(stripe / total - 0.35) <= 0.02, data  # HATCH_DUTY


def test_the_lit_section_face_renders_identically_twice() -> None:
    data = run_case("section3d", viewport=(700, 400), query="mode=look")
    assert data["identical"] is True
    assert "section-existing-line" in data["names"]


def test_a_north_face_drawn_west_to_east_is_not_culled() -> None:
    """A face looks out of the heightfield whichever way its edge runs (front-sided materials)."""
    data = run_case("section3d", viewport=(700, 600), query="mode=look&edge=N")
    assert data["coloured"] > 20_000, data
