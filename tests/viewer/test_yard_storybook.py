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


def test_studio_lambert_objects_are_banded_after_the_upgrade_pass() -> None:
    """M2-11d: a Lambert sphere (massing, objects) shows 3 bands, not a smooth gradient."""
    data = run_case("banded", query="what=sphere")
    assert data["distinctColours"] == 3, data["colours"]


def test_the_gpu_terrain_is_banded() -> None:
    """Ground and a lit object over it: at most 3 shades each (the terrain colour is uniform)."""
    data = run_case("banded", query="what=terrain")
    assert 2 <= data["distinctColours"] <= 6, data[
        "colours"
    ]  # terrain: <= 3 bands, sphere: <= 3 bands
