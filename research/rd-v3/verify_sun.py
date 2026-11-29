"""uv run --isolated --with pvlib==0.13.1 python research/rd-v3/verify_sun.py"""

import json
import subprocess
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pvlib

ROOT = Path(__file__).resolve().parents[2]
times = [
    pd.Timestamp(f"2026-{date} {hour}:00", tz=ZoneInfo("America/Edmonton"))
    for date in ["06-21", "11-28", "03-08"]
    for hour in ["08", "12", "18"]
]
reference = pvlib.solarposition.spa_python(pd.DatetimeIndex(times), 51.05, -114.07, altitude=1045)
rows = []
for when, (_, expected) in zip(times, reference.iterrows(), strict=True):
    js = (
        "import {solarPosition} from './research/rd-v3/solar.mjs';"
        "console.log(JSON.stringify(solarPosition(process.argv[1],51.05,-114.07)))"
    )
    actual = json.loads(
        subprocess.check_output(
            ["node", "--input-type=module", "-e", js, when.isoformat()], cwd=ROOT
        )
    )
    az, el = expected.azimuth, expected.elevation
    rows.append(
        dict(
            time=when.isoformat(),
            **actual,
            spaAzimuthDeg=az,
            spaElevationDeg=el,
            azErrorDeg=(actual["azimuthDeg"] - az + 180) % 360 - 180,
            elevationErrorDeg=actual["elevationDeg"] - el,
        )
    )
result = dict(
    reference=f"pvlib {pvlib.__version__} NREL SPA geometric elevation, altitude=1045m",
    lat=51.05,
    lon=-114.07,
    rows=rows,
)
(ROOT / "docs/rd-v3/evidence/solar.json").write_text(json.dumps(result, indent=2) + "\n")
assert max(max(abs(r["azErrorDeg"]), abs(r["elevationErrorDeg"])) for r in rows) < 0.1
