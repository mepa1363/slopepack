"""Studio gzip budgets: one initial set and one ceiling per lazy chunk (ADR 0029 decision 3).

The unit tests run on a synthetic manifest with chunks of known sizes. The build test reads the
real `viewer/studio-dist` (CI builds Studio first). Budgets live in `viewer/bundle-budget.json`
and are changed only by editing ADR 0029 in the same PR.
"""

from __future__ import annotations

import gzip
import json
import os
from pathlib import Path

import pytest
from tests.viewer.bundle_budget import Budget, evaluate, initial_files

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "yard" / "bundle"
STUDIO = ROOT / "viewer" / "studio-dist"
BUDGET = Budget.load(ROOT / "viewer" / "bundle-budget.json")


def _fixture() -> tuple[dict, dict]:
    return (
        json.loads((FIXTURE / "manifest.json").read_text()),
        json.loads((FIXTURE / "sizes.json").read_text()),
    )


def test_one_lazy_chunk_over_its_budget_is_the_only_failure() -> None:
    manifest, sizes = _fixture()
    result = evaluate(manifest, sizes, Budget(initial_gzip_bytes=300_000, lazy_gzip_bytes=200_000))
    assert [f.file for f in result.failures] == ["assets/big.js"]
    assert result.failures[0].kind == "lazy"
    assert result.failures[0].bytes == 301_000


def test_initial_set_is_the_entry_plus_its_static_imports_only() -> None:
    manifest, _ = _fixture()
    assert initial_files(manifest) == {"assets/app.js", "assets/vendor.js"}


def test_initial_total_over_budget_is_one_failure_naming_the_set() -> None:
    manifest, sizes = _fixture()
    result = evaluate(manifest, sizes, Budget(initial_gzip_bytes=150_000, lazy_gzip_bytes=400_000))
    assert [(f.kind, f.bytes) for f in result.failures] == [("initial", 200_000)]


def test_a_chunk_missing_from_the_sizes_is_an_error_not_a_pass() -> None:
    manifest, sizes = _fixture()
    del sizes["assets/small.js"]
    with pytest.raises(KeyError, match="assets/small.js"):
        evaluate(manifest, sizes, BUDGET)


def test_budget_file_follows_adr_0029() -> None:
    assert BUDGET.initial_gzip_bytes == 300_000
    assert BUDGET.lazy_gzip_bytes == 200_000


def test_studio_build_is_inside_its_budgets() -> None:
    manifest_path = STUDIO / ".vite" / "manifest.json"
    if not manifest_path.is_file():
        if os.environ.get("CI"):
            raise RuntimeError("CI must build Studio before running the bundle budget test")
        pytest.skip("viewer/studio-dist not built (cd viewer && npm run build)")
    manifest = json.loads(manifest_path.read_text())
    files = {c["file"] for c in manifest.values()}
    sizes = {f: len(gzip.compress((STUDIO / f).read_bytes(), 9)) for f in files}
    result = evaluate(manifest, sizes, BUDGET)
    assert result.failures == [], "; ".join(str(f) for f in result.failures)
