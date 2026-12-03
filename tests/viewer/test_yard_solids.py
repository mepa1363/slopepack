"""M3-06: the manifold WASM and the solids worker load only after the first wall commit."""

import re

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()

LAZY = re.compile(r"manifold.*\.wasm|solids\.worker")


def commit(page) -> None:  # type: ignore[no-untyped-def]
    page.evaluate("window.__commitWall()")


def test_nothing_of_manifold_loads_before_the_first_wall_commit() -> None:
    data = run_case("solids", actions=commit)
    assert [u for u in data["requests_at_ready"] if LAZY.search(u)] == [], data["requests_at_ready"]
    assert data["meshes"] == ["preview"], "the preview is what is drawn until the solid arrives"


def test_the_commit_fetches_the_wasm_once_and_the_solid_replaces_the_preview() -> None:
    data = run_case("solids", actions=commit)
    wasm = [u for u in data["requests"] if re.search(r"manifold.*\.wasm", u)]
    assert len(wasm) == 1, data["requests"]
    assert data["phase"] == "solid" and data["started"] is True
    assert abs(data["info"]["volume"] - 1.0) < 1e-6
    assert data["info"]["isManifold"] is True
