"""APP-01: the Yard app's layering rules (docs/YARD_APP.md), checked statically.

The app lives in `viewer/src/yard/app/`, loads lazily behind `?ui=yard`, and surfaces plug in by
folder, so none of these rules lets one surface (or Studio's first frame) depend on another.
"""

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "viewer" / "src"
APP = SRC / "yard" / "app"
IMPORT = re.compile(r"""(?:from\s+|import\s*\(\s*|import\s+)["']([^"']+)["']""")


def imports(path: Path) -> list[str]:
    return IMPORT.findall(path.read_text())


def test_route_has_no_imports() -> None:
    assert imports(APP / "route.ts") == []


def test_studio_main_reaches_the_app_only_through_route_and_one_dynamic_import() -> None:
    main = (SRC / "studio" / "main.ts").read_text()
    found = [i for i in imports(SRC / "studio" / "main.ts") if "yard/app" in i]
    assert sorted(found) == ["../yard/app/mount", "../yard/app/route"]
    assert len(re.findall(r"import\(\s*[\"']\.\./yard/app/mount[\"']", main)) == 1


def test_nothing_else_imports_the_app() -> None:
    offenders = []
    for path in sorted(SRC.rglob("*.ts")) + sorted(SRC.rglob("*.tsx")):
        if APP in path.parents or path.name == "main.ts" and path.parent.name == "studio":
            continue
        if any("yard/app" in i or i.startswith("./app/") for i in imports(path)):
            offenders.append(str(path.relative_to(SRC)))
    assert offenders == []


def test_scene3d_does_not_know_the_app() -> None:
    assert "yard/app" not in (SRC / "studio" / "scene3d.ts").read_text()


def test_surfaces_never_import_each_other() -> None:
    offenders = []
    for path in sorted((APP / "surfaces").rglob("*.ts*")):
        own = path.relative_to(APP / "surfaces").parts[0]
        for target in imports(path):
            parts = [p for p in target.split("/") if p not in (".", "")]
            if "surfaces" in parts:
                other = parts[parts.index("surfaces") + 1 :][:1]
                if other and other[0] != own:
                    offenders.append(f"{path.name} -> {target}")
            if target.startswith("../") and not target.startswith("../../"):
                offenders.append(f"{path.relative_to(APP)} -> {target}")  # a sibling folder
    assert offenders == []


def test_store_registry_and_router_stay_free_of_three_and_solid() -> None:
    for name in ("store.ts", "registry.ts", "router.ts"):
        bad = [
            i for i in imports(APP / name) if i.startswith(("three", "solid")) or i.endswith(".tsx")
        ]
        assert bad == [], f"{name} imports {bad}"


def test_each_verb_has_at_most_one_surface() -> None:
    verbs = []
    for index in sorted((APP / "surfaces").glob("*/index.ts")):
        verbs += re.findall(r"\bverb:\s*\"(\w+)\"", index.read_text())
    assert len(verbs) == len(set(verbs)), verbs
    assert "light" in verbs  # the example surface


def test_app_files_load_the_picking_and_camera_libraries_only_dynamically() -> None:
    """raycast.ts holds three-mesh-bvh and rig.ts camera-controls: a static import from the app
    would pull them into the chunk Studio's first frame shares (APP-03 measured +15 kB gzip)."""
    offenders = []
    for path in sorted(APP.rglob("*.ts")) + sorted(APP.rglob("*.tsx")):
        text = path.read_text()
        for match in re.finditer(
            r"^import\s[^;]*?from\s+[\"']([^\"']*(?:raycast|rig)\.ts)[\"']", text, re.M
        ):
            if "import type" not in match.group(0):
                offenders.append(f"{path.name}: {match.group(1)}")
    assert offenders == []
