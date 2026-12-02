"""stats-gl and the three.js Inspector load only with `?debug=perf` in development (plan M0-07).

A production Studio build must contain neither. A development-mode build must contain both, so
the production check cannot pass just because the detector looks for the wrong thing.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

VIEWER = Path(__file__).resolve().parents[2] / "viewer"
PRODUCTION = VIEWER / "studio-dist"
MARKERS = (
    "slopepack-debug-perf",
    "StatsGL",
    "three-inspector",
)  # our tag, stats-gl, the Inspector UI


def _bundle_text(root: Path) -> str:
    return "".join(p.read_text(errors="ignore") for p in sorted(root.rglob("*.js")))


def _imported_names(root: Path) -> set[str]:
    manifest = json.loads((root / ".vite" / "manifest.json").read_text())
    return {name for entry in manifest.values() for name in (entry.get("src", ""), entry["file"])}


def test_production_build_has_no_dev_tools():
    if not (PRODUCTION / ".vite" / "manifest.json").is_file():
        if os.environ.get("CI"):
            raise RuntimeError("CI must build Studio before running this test")
        pytest.skip("viewer/studio-dist not built (cd viewer && npm run build)")
    text = _bundle_text(PRODUCTION)
    found = [m for m in MARKERS if m in text]
    assert found == [], f"dev tools shipped in the production bundle: {found}"
    assert not [n for n in _imported_names(PRODUCTION) if "debug" in n or "stats" in n.lower()]


def test_development_build_has_the_dev_tools(tmp_path):
    npx = shutil.which("npx")
    if npx is None or not (VIEWER / "node_modules" / "vite").is_dir():
        pytest.skip("run npm ci in viewer/ first")
    out = tmp_path / "dev"
    done = subprocess.run(
        [
            npx,
            "vite",
            "build",
            "--config",
            "vite.studio.config.ts",
            "--mode",
            "development",
            "--outDir",
            str(out),
        ],
        cwd=VIEWER,
        env={**os.environ, "NODE_ENV": "development"},  # `vite build` only sets DEV under this
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    text = _bundle_text(out)
    missing = [m for m in MARKERS if m not in text]
    assert missing == [], f"the development build lacks {missing}: the detector is wrong"
    assert "src/yard/debug/perf.ts" in _imported_names(out)
