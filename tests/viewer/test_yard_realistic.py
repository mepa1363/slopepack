"""M9-01: the realistic pavers material loads its KTX2 set, compiles and draws.

The placeholder is 4x4 RGBA8: sRGB for colour, linear for ORM, colour spaces read from the files by
KTX2Loader. Software GL (WebGL 2): proves loading and shader compilation, not look or speed.
"""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def test_pavers_material_loads_its_ktx2_maps_and_draws() -> None:
    data = run_case("realistic", query="res=1k")
    assert data["materialType"] == "MeshStandardNodeMaterial"
    assert data["textureWidth"] == 1024  # the real 1k set (M9-04); the placeholders were 4 px
    assert data["colorSpace"] == "srgb"
    assert data["ormColorSpace"] == "srgb-linear"  # linear transfer function in the file
    assert data["kind"] == "pavers"
    assert data["drawnPixels"] > 0.1 * data["totalPixels"]
