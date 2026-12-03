"""M3-06: the manifold WASM and the solids worker load only after the first wall commit."""

import re

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()

LAZY = re.compile(r"manifold.*\.wasm|solids\.worker")


def settle(page) -> None:  # type: ignore[no-untyped-def]
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1500)


def commit(page) -> None:  # type: ignore[no-untyped-def]
    page.evaluate("window.__commitWall()")


def test_nothing_of_manifold_loads_before_the_first_wall_commit() -> None:
    # no commit: the preview is drawn, no worker exists, and after the page has gone quiet no
    # manifold or worker file was requested (so a background warm-up would be caught too)
    data = run_case("solids", actions=settle)
    assert data["started"] is False and data["phase"] == "preview"
    assert data["meshes"] == ["preview"]
    assert [u for u in data["requests"] if LAZY.search(u)] == [], data["requests"]


def test_the_commit_fetches_the_wasm_once_and_the_solid_replaces_the_preview() -> None:
    data = run_case("solids", actions=commit)
    assert [u for u in data["requests_at_ready"] if LAZY.search(u)] == []
    wasm = [u for u in data["requests"] if re.search(r"manifold.*\.wasm", u)]
    assert len(wasm) == 1, data["requests"]
    assert data["phase"] == "solid" and data["started"] is True
    assert data["meshes"] == ["solid"]
    assert abs(data["info"]["volume"] - 1.0) < 1e-6
    assert data["info"]["isManifold"] is True
