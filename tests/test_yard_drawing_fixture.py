"""The engine's real drawing reports, recorded for the viewer's report tests (M5-01).

The viewer's correction report shows the engine's own words, so its tests must use the engine's real
output, not invented text. This test regenerates the three reports and fails when the stored
file is stale.
Refresh with: UPDATE_FIXTURES=1 uv run pytest tests/test_yard_drawing_fixture.py
"""

import json
import math
import os
from pathlib import Path

from slopepack import drawing as d

FIXTURE = Path(__file__).parent / "fixtures" / "yard" / "drawing" / "reports.json"
ORIGIN = (705_000.0, 5_659_000.0)


def walk(
    corners: list[tuple[float, float]], step: float, closed: bool
) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    pairs = list(zip(corners, [*corners[1:], corners[0]], strict=True))
    for a, b in pairs if closed else pairs[:-1]:
        n = max(1, math.ceil(math.dist(a, b) / step))
        out += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
    return out


def wobble(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """A deterministic hand wobble of about 3 cm."""
    return [
        (x + 0.03 * math.sin(7.0 * k), y + 0.03 * math.cos(5.0 * k))
        for k, (x, y) in enumerate(points)
    ]


def preview(result: d.CleanResult) -> dict[str, object]:
    return {
        "closed": result.closed,
        "allowed_kinds": list(result.allowed_kinds),
        "report": result.report.to_dict(),
    }


def build() -> dict[str, object]:
    rect = [(ORIGIN[0] + x, ORIGIN[1] + y) for x, y in [(0, 0), (6, 0), (6, 4), (0, 4)]]
    closed_stroke = wobble(walk(rect, 0.1, True))
    closed_stroke.append(
        (closed_stroke[0][0] + 0.2, closed_stroke[0][1] + 0.1)
    )  # ends close to each other
    line_corners = [
        (ORIGIN[0], ORIGIN[1]),
        (ORIGIN[0] + 8, ORIGIN[1] + 1.0),
        (ORIGIN[0] + 8, ORIGIN[1]),
    ]
    open_stroke = wobble(walk(line_corners, 0.1, False))
    return {
        "closed_cleaned": preview(d.clean_stroke(closed_stroke, frame=None)),
        "closed_kept_raw": preview(d.clean_stroke(closed_stroke, frame=None, cleanup=False)),
        "open_line": preview(d.clean_stroke(open_stroke, frame=None)),
    }


def test_the_recorded_reports_are_the_engines_current_output() -> None:
    built = json.loads(json.dumps(build()))
    if os.environ.get("UPDATE_FIXTURES"):
        FIXTURE.write_text(json.dumps(built, indent=1, sort_keys=True) + "\n")
    assert json.loads(FIXTURE.read_text()) == built
