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
    if not (VIEWER / "node_modules" / "three").is_dir():
        pytest.skip("run npm ci in viewer/ first")
    done = subprocess.run(
        [node, "--test", "tests/massing.test.ts"], cwd=VIEWER, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-1500:]
