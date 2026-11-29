"""Replay the core offline WS2 controls and optionally the three pinned upstream comparisons."""

import argparse
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
p = argparse.ArgumentParser()
p.add_argument("--forks", action="store_true", help="Fetch/verify public pinned fork code and data")
p.add_argument("--cache", type=Path, help="Reusable public fork cache")
args = p.parse_args()
for script in ["controls", "parks", "capture", "verify", "browser_checks"]:
    subprocess.run([sys.executable, str(BASE / f"{script}.py")], check=True)
subprocess.run(["node", "--test", str(BASE / "registered-points.test.mjs")], check=True)
if args.forks:
    cmd = [sys.executable, str(BASE / "forks.py")]
    if args.cache:
        cmd.extend(["--cache", str(args.cache)])
    subprocess.run(cmd, check=True)
