"""No MVP code path imports a frozen R&D module (docs/MVP.md, ADR 0021).

The detector reads imports with `ast`, resolves them inside the slopepack package and follows
them transitively. Moving a module between the lists below is a deliberate act: edit the list in
the same change as the code and name ADR 0021.
"""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"

# Frozen R&D modules (docs/MVP.md "Frozen"): image providers, Blender and path-trace renderers,
# the private-deck replay adapter, identity review, and the experimental scene command.
# `scan-workspace` is a CLI function (cli.py, steps/package.py), not a module, so an import test
# cannot guard it. cli.py is not an entry point here because it also hosts the frozen commands.
FROZEN = frozenset(
    {
        "slopepack.blender_scene",
        "slopepack.fal_images",
        "slopepack.image_experiments",
        "slopepack.image_providers",
        "slopepack.object_identity",
        "slopepack.render_blender",
        "slopepack.render_controls",
        "slopepack.render_three",
        "slopepack.scene_glb",
        "slopepack.steps.scene",
    }
)

# Modules that look like R&D but are part of the MVP path today, so they are not frozen.
# scene_contract and scene_geometry carry the shared local-frame geometry used by the packaged
# editor and spatial_integrity (imported by check and Studio design). field_evidence is supported
# ("field" stays supported in docs/MVP.md). ADR 0021 moves camera and project_to_pixel out of
# scene_contract into a non-frozen camera module later (P5); add it here when it exists.
ALLOWED_UNFROZEN = frozenset(
    {
        "slopepack.scene_contract",
        "slopepack.scene_geometry",
        "slopepack.spatial_integrity",
        "slopepack.field_evidence",
    }
)

# Entry points: Studio and the pipeline steps that `slopepack run` executes, with their helpers.
# steps/scene.py is the frozen `scene` command and is excluded; surfaces is supported.
STUDIO = sorted(p for p in (SRC / "slopepack" / "studio").glob("*.py"))
STEPS = sorted(p for p in (SRC / "slopepack" / "steps").glob("*.py") if p.stem != "scene")


def module_name(path: Path, root: Path) -> str:
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def module_path(name: str, root: Path) -> Path | None:
    base = root.joinpath(*name.split("."))
    if base.with_suffix(".py").is_file():
        return base.with_suffix(".py")
    if (base / "__init__.py").is_file():
        return base / "__init__.py"
    return None


def direct_imports(path: Path, root: Path) -> set[str]:
    """Absolute dotted names imported by one file, including `from pkg import module`."""
    package = module_name(path, root).split(".")
    if path.name != "__init__.py":
        package = package[:-1]
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                keep = len(package) - (node.level - 1)
                base = ".".join(package[:keep] + ([node.module] if node.module else []))
            else:
                base = node.module or ""
            found.add(base)
            found.update(f"{base}.{alias.name}" for alias in node.names)
    return found


def reachable(entry: Path, root: Path, top: str = "slopepack") -> dict[str, list[str]]:
    """Every in-package module reachable from `entry`, mapped to one import chain reaching it."""
    start = module_name(entry, root)
    chains: dict[str, list[str]] = {start: [start]}
    queue = [start]
    while queue:
        name = queue.pop()
        path = module_path(name, root)
        if path is None:
            continue
        for imported in direct_imports(path, root):
            if not (imported == top or imported.startswith(top + ".")):
                continue
            # Importing a.b.c also runs a and a.b.
            parts = imported.split(".")
            for i in range(1, len(parts) + 1):
                dotted = ".".join(parts[:i])
                if dotted not in chains and module_path(dotted, root) is not None:
                    chains[dotted] = [*chains[name], dotted]
                    queue.append(dotted)
    return chains


def violations(entries: list[Path], root: Path, frozen: frozenset[str]) -> list[str]:
    found = []
    for entry in entries:
        for name, chain in reachable(entry, root).items():
            if name in frozen:
                found.append(" -> ".join(chain))
    return found


def test_the_lists_do_not_overlap_and_name_real_modules() -> None:
    assert not FROZEN & ALLOWED_UNFROZEN
    for name in FROZEN | ALLOWED_UNFROZEN:
        assert module_path(name, SRC) is not None, name


def test_the_entry_points_exist() -> None:
    assert len(STUDIO) >= 6
    assert {p.stem for p in STEPS} >= {"clip", "derive", "check", "package", "fuse", "dem"}


@pytest.mark.parametrize("entry", [*STUDIO, *STEPS], ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_no_mvp_module_imports_a_frozen_module(entry: Path) -> None:
    assert violations([entry], SRC, FROZEN) == []


def test_the_detector_fails_on_a_direct_and_a_transitive_frozen_import(tmp_path: Path) -> None:
    pkg = tmp_path / "slopepack"
    (pkg / "steps").mkdir(parents=True)
    for init in (pkg / "__init__.py", pkg / "steps" / "__init__.py"):
        init.write_text("")
    (pkg / "fal_images.py").write_text("X = 1\n")
    (pkg / "helper.py").write_text("from slopepack import fal_images\n")
    (pkg / "steps" / "direct.py").write_text("import slopepack.fal_images\n")
    (pkg / "steps" / "relative.py").write_text("from .. import fal_images\n")
    (pkg / "steps" / "indirect.py").write_text("from slopepack.helper import X\n")
    (pkg / "steps" / "clean.py").write_text("import json\nfrom slopepack import helper_free\n")
    (pkg / "helper_free.py").write_text("Y = 2\n")
    frozen = frozenset({"slopepack.fal_images"})

    for name in ("direct", "relative", "indirect"):
        bad = violations([pkg / "steps" / f"{name}.py"], tmp_path, frozen)
        assert bad and bad[0].endswith("slopepack.fal_images"), name
    assert violations([pkg / "steps" / "indirect.py"], tmp_path, frozen) == [
        "slopepack.steps.indirect -> slopepack.helper -> slopepack.fal_images"
    ]
    assert violations([pkg / "steps" / "clean.py"], tmp_path, frozen) == []
