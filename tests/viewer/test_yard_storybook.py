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
    assert run_case("section", viewport=(700, 400))["identical"] is True
