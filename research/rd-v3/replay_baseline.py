"""Replay the existing viewer and alternative-engine probes without replacing v2 evidence."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
V2 = ROOT / "research/spatial-canvas"
OUT = ROOT / "docs/rd-v3/evidence/baseline"
OUT.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as scratch:
    trial = Path(scratch)
    folder = trial / "research/spatial-canvas"
    field = folder / "field"
    field.mkdir(parents=True)
    (folder / "evidence").symlink_to(OUT, target_is_directory=True)
    (folder / "fixtures.json").symlink_to(V2 / "fixtures.json")
    (trial / "viewer").symlink_to(ROOT / "viewer", target_is_directory=True)
    shutil.copyfile(V2 / "field/baseline.py", field / "baseline.py")
    subprocess.run(
        [sys.executable, str(field / "baseline.py")],
        check=True,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        cwd=ROOT,
    )
    engine = field / "engines"
    engine.mkdir()
    for f in ["probe.mjs", "package.json", "package-lock.json"]:
        shutil.copyfile(V2 / "field/engines" / f, engine / f)
    subprocess.run(
        ["npm", "ci", "--ignore-scripts", "--no-fund", "--no-audit"], cwd=engine, check=True
    )
    subprocess.run(["node", "probe.mjs"], cwd=engine, check=True)
