"""M2-04: the camera rig switches Orbit, Plan and Walk in a real browser (camera-controls)."""

import math

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def test_modes_place_the_camera_where_the_frames_say() -> None:
    data = run_case("cameras", viewport=(800, 600))
    assert data["orbit"]["position"][1] > 0 and data["polar"] < math.pi / 2
    assert data["plan"]["ortho"] is True
    x, y, z = data["plan"]["position"]
    assert (round(x, 3), round(z, 3)) == (10.0, -15.0) and y > 50  # above the box centre
    walk = data["walk"]["position"]
    assert walk[1] == pytest.approx(data["groundAtCentre"] + 1.6, abs=0.01)  # eye 1.6 m up
