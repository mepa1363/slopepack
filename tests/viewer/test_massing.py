"""Viewer massing geometry (house, trees, fences) under plain node. No browser needed."""

import shutil
import subprocess
from pathlib import Path

import pytest

VIEWER = Path(__file__).resolve().parents[2] / "viewer"


def test_massing_unit_tests_pass():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    major, minor = (int(part) for part in version.lstrip("v").split(".")[:2])
    if (major, minor) < (22, 18):  # type stripping is on by default from Node 22.18
        pytest.skip(f"node {version} cannot run TypeScript tests (needs 22.18 or newer)")
    if not (VIEWER / "node_modules" / "three").is_dir():
        pytest.skip("run npm ci in viewer/ first")
    done = subprocess.run(
        [node, "--test", "tests/massing.test.ts"], cwd=VIEWER, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-1500:]
