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
    assert initial_files(manifest) == {"assets/app.js", "assets/vendor.js", "assets/shared.js"}


def test_the_first_frame_set_adds_the_scene_entry_and_its_static_imports() -> None:
    manifest, sizes = _fixture()
    assert initial_files(manifest, "src/small.ts") == {
        "assets/app.js",
        "assets/vendor.js",
        "assets/shared.js",
        "assets/small.js",
    }
    result = evaluate(manifest, sizes, Budget(301_000, 200_000, "src/small.ts"))
    assert result.initial_bytes == 301_000  # 100 + 100 + 1 + 100 kB
    assert [f.file for f in result.failures] == ["assets/big.js"]  # big is still lazy
    over = evaluate(manifest, sizes, Budget(300_999, 400_000, "src/small.ts"))
    assert [(f.kind, f.bytes) for f in over.failures] == [("initial", 301_000)]


def test_initial_total_over_budget_is_one_failure_naming_the_set() -> None:
    manifest, sizes = _fixture()
    result = evaluate(manifest, sizes, Budget(initial_gzip_bytes=150_000, lazy_gzip_bytes=400_000))
    assert [(f.kind, f.bytes) for f in result.failures] == [("initial", 201_000)]


@pytest.mark.parametrize(
    ("initial_total", "lazy", "failures"),
    [(300_000, 200_000, 0), (300_001, 200_000, 1), (300_000, 200_001, 1)],
)
def test_limits_are_inclusive(initial_total: int, lazy: int, failures: int) -> None:
    manifest, sizes = _fixture()
    sizes.update({"assets/app.js": initial_total - 2_000, "assets/vendor.js": 1_000})
    sizes.update({"assets/small.js": lazy, "assets/big.js": 1_000})
    result = evaluate(manifest, sizes, Budget(300_000, 200_000))
    assert len(result.failures) == failures


def test_wasm_and_other_assets_are_not_lazy_js_chunks() -> None:
    manifest, sizes = _fixture()
    manifest["x.wasm"] = {"file": "assets/x.wasm"}
    sizes["assets/x.wasm"] = 900_000
    assert [f.file for f in evaluate(manifest, sizes, Budget(300_000, 200_000)).failures] == [
        "assets/big.js"
    ]


def test_a_chunk_missing_from_the_sizes_is_an_error_not_a_pass() -> None:
    manifest, sizes = _fixture()
    del sizes["assets/small.js"]
    with pytest.raises(KeyError, match="assets/small.js"):
        evaluate(manifest, sizes, Budget(300_000, 200_000))


def test_budget_file_follows_adr_0029() -> None:
    # D8: locked at measured + 10 % on the first-3D-frame set (279,756 B gzip at M0).
    assert BUDGET.initial_gzip_bytes == 308_000
    assert BUDGET.lazy_gzip_bytes == 200_000
    assert BUDGET.first_frame_entry == "src/studio/scene3d.ts"
    # M3-06: measured 208,680 B gzip for manifold.wasm, locked at + 10 %.
    assert BUDGET.wasm_gzip_bytes == 230_000


def test_the_manifold_wasm_is_one_lazy_file_inside_its_budget() -> None:
    dist = Path(__file__).resolve().parents[2] / "viewer" / "yardtest-dist"
    if not dist.is_dir():
        if os.environ.get("CI"):
            raise RuntimeError("CI must build the viewer before the bundle budget test")
        pytest.skip("viewer/yardtest-dist not built (cd viewer && npm run build:yardtest)")
    wasm = sorted((dist / "assets").glob("manifold*.wasm"))
    assert len(wasm) == 1, f"expected exactly one manifold wasm, found {wasm}"
    assert BUDGET.wasm_gzip_bytes is not None
    size = len(gzip.compress(wasm[0].read_bytes(), 9))
    assert size <= BUDGET.wasm_gzip_bytes, f"manifold.wasm is {size} B gzip"
    # it is fetched by the lazy manifold chunk only: no entry or first chunk names it
    html = (dist / "yardtest.html").read_text()
    assert "manifold" not in html


def test_the_studio_build_emits_the_ktx2_transcoder_the_loader_fetches() -> None:
    """KTX2Loader fetches basis_transcoder.js and basis_transcoder.wasm by those fixed names.

    realistic.ts points the loader at the chunk directory (`new URL("./", import.meta.url)`),
    and vite.realistic.mjs emits the two files there, unhashed. This reads the Studio output.
    """
    if not (STUDIO / "assets").is_dir():
        if os.environ.get("CI"):
            raise RuntimeError("CI must build Studio before running the bundle budget test")
        pytest.skip("viewer/studio-dist not built (cd viewer && npm run build)")
    for name in ("basis_transcoder.js", "basis_transcoder.wasm"):
        path = STUDIO / "assets" / name
        assert path.is_file() and path.stat().st_size > 0, f"studio build is missing assets/{name}"
    html = (STUDIO / "studio.html").read_text()
    assert "basis_transcoder" not in html


def test_the_studio_build_carries_one_manifold_wasm_inside_its_budget() -> None:
    """M3-11b: the Shape surface builds wall solids in Studio, so its build emits the WASM."""
    if not (STUDIO / "assets").is_dir():
        if os.environ.get("CI"):
            raise RuntimeError("CI must build Studio before running the bundle budget test")
        pytest.skip("viewer/studio-dist not built (cd viewer && npm run build)")
    wasm = sorted((STUDIO / "assets").glob("manifold*.wasm"))
    assert len(wasm) == 1, f"expected exactly one manifold wasm, found {wasm}"
    assert BUDGET.wasm_gzip_bytes is not None
    size = len(gzip.compress(wasm[0].read_bytes(), 9))
    assert size <= BUDGET.wasm_gzip_bytes, f"manifold.wasm is {size} B gzip"
    assert (
        "manifold" not in (STUDIO / "studio.html").read_text()
    )  # fetched lazily, never by the first page


def test_studio_build_is_inside_its_budgets() -> None:
    manifest_path = STUDIO / ".vite" / "manifest.json"
    if not manifest_path.is_file():
        if os.environ.get("CI"):
            raise RuntimeError("CI must build Studio before running the bundle budget test")
        pytest.skip("viewer/studio-dist not built (cd viewer && npm run build)")
    manifest = json.loads(manifest_path.read_text())
    files = {c["file"] for c in manifest.values()}
    sizes = {f: len(gzip.compress((STUDIO / f).read_bytes(), 9)) for f in files}
    assert manifest["studio.html"]["isEntry"], "Studio entry renamed or build config changed"
    result = evaluate(manifest, sizes, BUDGET)
    assert result.initial_bytes > 0
    print(
        f"initial set {result.initial_bytes} B gzip; lazy {result.lazy_bytes}"
    )  # M0-05 reads this
    assert result.failures == [], "; ".join(str(f) for f in result.failures)
    # M2: these chunk groups (vite.studio.config.ts) are lazy-only; a static import would put one in
    # the first-frame set. Naming them makes the config comment a checked rule.
    first_frame = initial_files(manifest, BUDGET.first_frame_entry)
    pulled = sorted(
        f
        for f in first_frame
        if Path(f).name.startswith(("yard-interact", "instanced-mesh", "raycast"))
    )
    assert pulled == [], f"lazy-only chunks are in the first-frame set: {pulled}"
    # M2-14: the post pipeline (GTAO, ink) is a dynamic entry that no first-frame chunk contains.
    post = manifest["src/yard/render/post.ts"]
    assert post.get("isDynamicEntry"), "render/post.ts must stay a lazy chunk"
    assert post["file"] not in first_frame
    gtao = [f for f in first_frame if "GTAONode" in (STUDIO / f).read_text()]
    assert not gtao, f"GTAO is in the first-frame set: {gtao}"
    # TRAA, SSR and SMAA are post nodes. They load from the lazy post chunk, not the first frame.
    for name in ("TRAANode", "SSRNode", "SMAANode"):
        hit = [f for f in first_frame if name in (STUDIO / f).read_text()]
        assert not hit, f"{name} is in the first-frame set: {hit}"
    # M2-15: Solid and the TruthChip readout live in the yard-hud dynamic entry only.
    hud = manifest["src/yard/hud/yard-hud.tsx"]
    assert hud.get("isDynamicEntry") and hud["file"] not in first_frame
    solid_in_first = [
        f
        for f in first_frame
        if f.endswith(".js") and "_$SOLID_EVENT_OWNER" in (STUDIO / f).read_text()
    ]
    assert not solid_in_first, f"Solid is in the first-frame set: {solid_in_first}"
    assert "_$SOLID_EVENT_OWNER" in (STUDIO / hud["file"]).read_text() or any(
        "_$SOLID_EVENT_OWNER" in (STUDIO / manifest[k]["file"]).read_text()
        for k in hud.get("imports", [])
        if manifest[k]["file"].endswith(".js")
    ), "the Solid marker is gone: update this check"
    # M9: the KTX2 loader (realistic textures, sky) is lazy; no first-frame chunk may hold it.
    in_first_frame = [
        f for f in sorted(first_frame) if "THREE.KTX2Loader" in (STUDIO / f).read_text()
    ]
    assert in_first_frame == [], f"the KTX2 loader is in the first-frame set: {in_first_frame}"
    for entry in ("src/yard/render/materials/realistic.ts", "src/yard/render/sky.ts"):
        assert manifest[entry].get("isDynamicEntry"), f"{entry} must be a dynamic entry"
    # APP-01: the Yard app (?ui=yard) is one lazy entry; Studio's first frame never loads it.
    app = manifest.get("src/yard/app/mount.ts")
    assert app is not None and app.get("isDynamicEntry"), "the Yard app must be a dynamic entry"
    assert app["file"] not in first_frame, "the Yard app chunk is in the first-frame set"
    # The picking module is a dynamic entry and nothing static reaches its chunk or its imports.
    raycast = manifest.get("src/yard/interact/raycast.ts")
    if raycast is not None:
        assert raycast.get("isDynamicEntry"), "raycast.ts must be a dynamic entry"
        # its imports are the shared three chunks (already first-frame); its own chunk must not be
        assert raycast["file"] not in first_frame, "the picking chunk is in the first-frame set"


def test_a_first_frame_entry_that_is_not_in_the_manifest_is_an_error() -> None:
    manifest, sizes = _fixture()
    with pytest.raises(KeyError, match="src/gone.ts"):
        evaluate(manifest, sizes, Budget(300_000, 200_000, "src/gone.ts"))
