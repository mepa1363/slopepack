"""Yard document modules (schema validator, apply, history, sync) under plain node."""

import shutil
import subprocess
from pathlib import Path

import pytest

VIEWER = Path(__file__).resolve().parents[2] / "viewer"
TESTS = [
    "tests/yard/schema.test.ts",
    "tests/yard/parity.test.ts",
    "tests/yard/history.test.ts",
    "tests/yard/sync.test.ts",
]


def test_yard_doc_unit_tests_pass():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    major, minor = (int(part) for part in version.lstrip("v").split(".")[:2])
    if (major, minor) < (22, 18):  # type stripping is on by default from Node 22.18
        pytest.skip(f"node {version} cannot run TypeScript tests (needs 22.18 or newer)")
    if not (VIEWER / "node_modules" / "three").is_dir():
        pytest.skip("run npm ci in viewer/ first")
    done = subprocess.run([node, "--test", *TESTS], cwd=VIEWER, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-1500:]


def test_generated_ops_types_are_current():
    node = shutil.which("node")
    if node is None or not (VIEWER / "node_modules" / "json-schema-to-typescript").is_dir():
        pytest.skip("run npm ci in viewer/ first")
    done = subprocess.run(
        [node, "scripts/gen-ops.mjs", "--check"], cwd=VIEWER, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
