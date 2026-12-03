"""M9-01: the realistic pavers material loads its KTX2 set and builds a PBR node material.

The placeholder is 4x4 sRGB RGBA8. Software GL (WebGL 2): proves loading, not look or speed.
"""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def test_pavers_material_loads_its_ktx2_colour_map() -> None:
    data = run_case("realistic", query="res=1k")
    assert data["materialType"] == "MeshStandardNodeMaterial"
    assert data["textureWidth"] == 4
    assert data["colorSpace"] == "srgb"
    assert data["kind"] == "pavers"
    assert data["hasNormalNode"] is True
