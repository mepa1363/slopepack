"""Studio JS chunks must stay under 500 kB (Vite warning limit). Needs `npm run build`."""

import json
import os
from pathlib import Path

import pytest

ASSETS = Path(__file__).resolve().parents[2] / "viewer" / "studio-dist" / "assets"
LIMIT = 500_000

if not ASSETS.is_dir():
    if os.environ.get("CI"):
        raise RuntimeError("CI must build Studio before running the bundle-size test")
    pytest.skip(
        "viewer/studio-dist not built (cd viewer && npm run build)", allow_module_level=True
    )

CHUNKS = sorted(ASSETS.glob("*.js"))


def test_studio_build_emits_javascript_chunks():
    assert CHUNKS, "no Studio JS chunks were built"


# Known blocker: three.js ships as one ~533 kB ES module after tree-shaking, so no bundler
# option can split it. Strict xfail keeps it visible and fails the moment it gets under 500 kB.
KNOWN_OVERSIZE = pytest.mark.xfail(
    strict=True, reason="three.js alone is ~533 kB minified and is a single module"
)


def _case(chunk: Path):
    marks = [KNOWN_OVERSIZE] if chunk.name.startswith("three-") else []
    return pytest.param(chunk, id=chunk.name, marks=marks)


@pytest.mark.parametrize("chunk", [_case(c) for c in CHUNKS])
def test_studio_chunk_under_500_kb(chunk: Path):
    size = chunk.stat().st_size
    assert size < LIMIT, f"{chunk.name} is {size} bytes; the limit is {LIMIT}"


BUDGET = json.loads((ASSETS.parents[1] / "bundle-budget.json").read_text())
THREE_GROWTH_CEILING = next(b["maxBytes"] for b in BUDGET["budgets"] if b["name"] == "three")


def test_three_chunk_does_not_grow():
    # The ceiling is viewer/bundle-budget.json; the build gate allows exactly the limit.
    (three,) = [c for c in CHUNKS if c.name.startswith("three-")]
    assert three.stat().st_size <= THREE_GROWTH_CEILING
