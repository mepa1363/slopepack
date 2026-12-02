"""M2-01: the GPU terrain's displacement (height texture + positionNode) matches the CPU mirror.

Plane z = 0.2 * north seen from the east and slightly above, orthographic at 80 px/m (WebGL 2,
software GL). The plane is edge-on from exactly the east, so the camera is tilted. For each probe
column the band's top and bottom pixel rows must sit within 1.5 px of the rows the mirror's height
gives. If the positionNode were dropped the grid would be flat at height 0 and every probe fails.
"""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


@pytest.mark.parametrize("cap", [256, 16])
def test_gpu_heights_match_the_cpu_mirror(cap: int) -> None:
    data = run_case("terrain", query=f"cap={cap}", viewport=(1000, 560))
    assert data["backend"] == "webgl2"
    for probe in data["probes"]:
        assert probe["top"] >= 0, probe
        assert abs(probe["top"] - probe["expectedTop"]) <= 1.5, probe
        assert abs(probe["bottom"] - probe["expectedBottom"]) <= 1.5, probe


def test_a_cap_below_the_lot_size_decimates_the_grid() -> None:
    data = run_case("terrain", query="cap=16", viewport=(1000, 560))
    assert data["grid"] == {"nx": 16, "ny": 16}
