"""The generated pydantic models match schema/design_ops.schema.json (M1-01)."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_generated_models_are_current():
    done = subprocess.run(
        [sys.executable, "scripts/gen_ops.py", "--check"], cwd=ROOT, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stdout + done.stderr
