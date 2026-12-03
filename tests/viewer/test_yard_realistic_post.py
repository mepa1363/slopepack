"""M9-02: the post pipeline's node list per look and tier, and the sun rig across looks.

The plan row: on the low tier the pipeline holds neither TRAA nor SSR. The shadow study must be the
same in both looks at the same quality tier (shadow-map size differs by tier by design, so tiers are
not compared with each other). Software GL (WebGL 2): proves the graphs compile and the shadow edges
agree, not look or speed.
"""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


@pytest.mark.parametrize("look", ["stylized", "realistic"])
def test_low_tier_pipeline_has_neither_traa_nor_ssr(look: str) -> None:
    data = run_case("post", query=f"tier=low&look={look}", viewport=(320, 240))
    assert data["nodes"] == ["scene", "mask", "outline"]


def test_realistic_medium_compiles_with_traa_and_draws() -> None:
    data = run_case("post", query="tier=medium&look=realistic&settle=1", viewport=(320, 240))
    assert data["nodes"] == ["scene", "gtao", "velocity", "traa", "mask", "outline"]
    assert data["finalDrawn"] > 0


def test_realistic_high_adds_ssr() -> None:
    data = run_case("post", query="tier=high&look=realistic&settle=1", viewport=(320, 240))
    assert data["nodes"] == ["scene", "gtao", "ssr", "velocity", "traa", "mask", "outline"]
    assert data["finalDrawn"] > 0


def test_shadow_edges_are_the_same_in_both_looks() -> None:
    edges = {
        look: run_case("shadow", query=f"look={look}", viewport=(720, 720))["edges"]
        for look in ("stylized", "realistic")
    }
    assert edges["stylized"], edges  # a north-south scan crosses the shadow: it has edges
    assert edges["stylized"] == edges["realistic"]
