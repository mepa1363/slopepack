"""M8-02 reality view: read-only, WebGL-only, and never part of Studio's bundle."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from slopepack.scan_fit import Pose

ROOT = Path(__file__).resolve().parents[2]
VIEWER = ROOT / "viewer"
REALITY = VIEWER / "src" / "yard" / "reality"
FIXTURE = ROOT / "tests" / "fixtures" / "yard" / "reality_align.json"
FORBIDDEN = re.compile(
    r"""(?:from|import)\s*\(?\s*["'][^"']*(doc/(apply|history|branches|ops|plants)|/engine/|/kernel/|three/webgpu)[^"']*["']"""
)
TESTS = [
    "tests/yard/reality-align.test.ts",
    "tests/yard/reality-frame.test.ts",
    "tests/yard/reality-session.test.ts",
    "tests/yard/reality-loader.test.ts",
]


def test_reality_node_tests_pass() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    if not (VIEWER / "node_modules" / "three").is_dir():
        pytest.skip("run npm ci in viewer/ first")
    done = subprocess.run([node, "--test", *TESTS], cwd=VIEWER, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-1500:]


def test_the_reality_module_has_no_write_path_and_no_webgpu() -> None:
    files = sorted(REALITY.glob("*.ts"))
    assert {f.name for f in files} >= {"align.ts", "frame.ts", "session.ts", "loader.ts", "view.ts"}
    for file in files:
        assert not FORBIDDEN.search(file.read_text()), f"{file.name} imports a write path or webgpu"


def test_only_the_spark_backend_may_import_spark() -> None:
    allowed = REALITY / "spark-backend.ts"
    for file in (VIEWER / "src").rglob("*.ts*"):
        if file != allowed:
            assert "@sparkjsdev/spark" not in file.read_text(), file


def test_studio_and_the_packaged_viewer_never_import_the_reality_view() -> None:
    for file in (VIEWER / "src").rglob("*.ts*"):
        if REALITY in file.parents:
            continue
        assert not re.search(r"""["'][^"']*reality/[^"']*["']""", file.read_text()), (
            f"{file} pulls the reality view in"
        )


def test_studio_build_contains_no_spark() -> None:
    dist = VIEWER / "studio-dist"
    if not dist.is_dir():
        pytest.skip("run npm run build in viewer/ first")
    for file in dist.rglob("*.js"):
        assert "SparkRenderer" not in file.read_text(errors="ignore"), file


def test_the_forbidden_pattern_catches_dynamic_and_side_effect_imports() -> None:
    assert FORBIDDEN.search('const m = await import("../doc/apply.ts")')
    assert FORBIDDEN.search('import "../doc/plants.ts"')
    assert FORBIDDEN.search('import { x } from "three/webgpu"')
    assert not FORBIDDEN.search('import { emptyDoc } from "../doc/document.ts"')


def test_the_fixture_uses_scan_fits_rotation_convention() -> None:
    data = json.loads(FIXTURE.read_text())
    pose = Pose(**data["pose"])
    placed = pose.forward(np.array(data["splat"]))
    expected = np.array(data["surveyed"]) - data["origin"]
    expected[:, 2] -= data["delta_z_m"]
    assert np.allclose(placed, expected, atol=1e-9)


def test_reality_build_is_inside_its_own_budget() -> None:
    """ADR 0029 D17: page 150,000 B, Spark chunk 1,050,000 B gzip (measured + 10 %)."""
    import gzip

    assets = ROOT / "viewer" / "reality-dist" / "assets"
    if not assets.is_dir():
        pytest.skip("viewer/reality-dist is not built (npm run build:reality)")
    sizes = {f.name: len(gzip.compress(f.read_bytes(), 9)) for f in assets.glob("*.js")}
    spark = {k: v for k, v in sizes.items() if k.startswith("spark-backend")}
    page = {k: v for k, v in sizes.items() if not k.startswith("spark-backend")}
    assert spark and all(v <= 1_050_000 for v in spark.values()), spark
    assert page and all(v <= 150_000 for v in page.values()), page
