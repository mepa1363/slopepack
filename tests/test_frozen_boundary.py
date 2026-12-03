"""No Studio module and no pipeline step imports a frozen R&D module (docs/MVP.md, ADR 0021).

Scope: `src/slopepack/studio/*.py` and `src/slopepack/steps/*.py`,
except the frozen `steps/scene.py`.
`cli.py` is a known exception, not covered by that claim: it imports the frozen `scene` and
`identity` commands at module level, so importing the CLI loads frozen modules. The exact set it
reaches is pinned below (KNOWN_CLI_REACHES). Follow-up: import the frozen commands lazily inside
their command functions, then empty that set.

The detector reads static `import` and `from ... import` statements with `ast`, resolves them
inside the slopepack package and follows them transitively. It does not detect
`importlib.import_module` or `__import__`; `src/` uses neither today.

Moving a module between the lists is a deliberate act: edit the list in the same change as the
code and name ADR 0021 (or ADR 0029 for the M7 image stack).
"""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"

# Frozen R&D modules (docs/MVP.md "Frozen"): Blender and path-trace renderers,
# identity review, and the experimental scene command. Not guarded here, because it lives outside
# `src/slopepack`: the private-deck replay adapter (research/rd-v3/canvas/private_replay.py).
# `scan-workspace` is a CLI function (cli.py, steps/package.py), not a module, so an import test
# cannot guard it either.
FROZEN = frozenset(
    {
        "slopepack.blender_scene",
        "slopepack.object_identity",
        "slopepack.render_blender",
        "slopepack.render_three",
        "slopepack.scene_glb",
        "slopepack.steps.scene",
    }
)

# Modules that look like R&D but are on the MVP path today, so they are not frozen. The test
# asserts each one is reachable from a Studio module or pipeline step. scene_contract holds the
# shared local-frame types (and today the Camera); scene_geometry and spatial_integrity are
# imported by check and Studio design. ADR 0021: Camera and project_to_pixel moved to
# `slopepack.camera`, which scene_contract re-exports and Studio's photo overlay uses (M7-03).
ALLOWED_UNFROZEN = frozenset(
    {
        "slopepack.camera",
        "slopepack.scene_contract",
        "slopepack.scene_geometry",
        "slopepack.spatial_integrity",
    }
)

# Neither frozen nor on a Studio/step path, and listed on purpose so a new module cannot slip in
# unclassified: the CLI entry point (a known exception, see the docstring), the supported `field`
# command's module (reached only through cli.py and frozen modules), and the rules data package
# (read by file path, not imported). The M7 image stack (ADR 0029) sits here until Studio
# imports it.
OTHER = frozenset(
    {
        "slopepack.canonical",
        "slopepack.cli",
        "slopepack.design_ops",
        "slopepack.design_ops_models",
        "slopepack.fal_images",
        "slopepack.field_evidence",
        "slopepack.grading",
        "slopepack.image_experiments",
        "slopepack.image_providers",
        "slopepack.paint",
        "slopepack.render_controls",
        "slopepack.rules",
        "slopepack.sun",
        "slopepack.serve",
    }
)

# The frozen modules importing `slopepack.cli` loads today. Remove entries as the CLI goes lazy.
KNOWN_CLI_REACHES = frozenset(
    {
        "slopepack.object_identity",
        "slopepack.scene_glb",
        "slopepack.steps.scene",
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


def all_modules() -> set[str]:
    return {module_name(p, SRC) for p in (SRC / "slopepack").rglob("*.py")}


def entry_reach() -> set[str]:
    found: set[str] = set()
    for entry in [*STUDIO, *STEPS]:
        found |= set(reachable(entry, SRC))
    return found


def test_the_lists_do_not_overlap_and_name_real_modules() -> None:
    assert not FROZEN & ALLOWED_UNFROZEN
    assert not (FROZEN | ALLOWED_UNFROZEN) & OTHER
    for name in FROZEN | ALLOWED_UNFROZEN | OTHER | KNOWN_CLI_REACHES:
        assert module_path(name, SRC) is not None, name


def test_allowed_unfrozen_modules_are_really_on_the_mvp_path() -> None:
    assert ALLOWED_UNFROZEN <= entry_reach() - FROZEN


def test_every_module_is_classified() -> None:
    unclassified = all_modules() - FROZEN - ALLOWED_UNFROZEN - OTHER - entry_reach()
    assert not unclassified, f"classify these in the boundary test: {sorted(unclassified)}"


def test_the_cli_reaches_exactly_the_known_frozen_modules() -> None:
    reached = set(reachable(SRC / "slopepack" / "cli.py", SRC)) & FROZEN
    assert reached == KNOWN_CLI_REACHES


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
