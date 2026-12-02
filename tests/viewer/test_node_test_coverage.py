"""Every viewer node test is listed in `npm test`, and CI runs `npm test` on a capable Node."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIEWER = ROOT / "viewer"
CI = ROOT / ".github" / "workflows" / "ci.yml"


def _listed() -> set[str]:
    script = json.loads((VIEWER / "package.json").read_text())["scripts"]["test"]
    listed: set[str] = set()
    for pattern in re.findall(r"tests/\S+\.test\.ts", script):
        # `*` is expanded by node itself; a pattern with no `*` is a single file
        listed |= {p.relative_to(VIEWER).as_posix() for p in VIEWER.glob(pattern)}
    return listed


def test_every_node_test_file_is_in_the_npm_test_script():
    on_disk = {p.relative_to(VIEWER).as_posix() for p in (VIEWER / "tests").rglob("*.test.ts")}
    assert on_disk, "no node test files found"
    assert sorted(on_disk - _listed()) == [], "files missing from viewer/package.json test"
    assert sorted(_listed() - on_disk) == [], "script lists files that do not exist"


def test_ci_runs_npm_test_on_node_with_type_stripping():
    lines = [ln for ln in CI.read_text().splitlines() if not ln.lstrip().startswith("#")]
    text = "\n".join(lines)
    assert re.search(r"- run: .*\bnpm (run )?test\b", text), "CI does not run npm test"
    found = re.search(r"node-version:\s*(\d+)(?:\.(\d+))?", text)
    assert found, "CI node-version must be a numeric version"
    major, minor = int(found.group(1)), found.group(2)
    # a bare major resolves to the latest minor; only an explicit minor can be too old
    too_old = major < 22 or (major == 22 and minor is not None and int(minor) < 18)
    assert not too_old, f"node {found.group(0)} cannot strip types (needs 22.18 or newer)"
