"""Rewrite the regression checksums in tests/fixtures/yard/grading/*.json from grading.py.

Not a test. The probes, counts and plan numbers in the fixtures are analytic and hand-written;
`design_sum` and `changed_cells` only lock the whole raster so Python and TypeScript cannot
drift apart. Run `uv run python tests/yard/regen_grading_fixtures.py` after an intended change.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_grading import FIXTURES, grid_of, load, plane, rasterize_stamps, specs_of  # noqa: E402

for name in ("terrace_plane.json", "batter_flat.json"):
    fx = load(name)
    grid = grid_of(fx)
    existing = plane(fx, grid)
    out = rasterize_stamps(existing, grid, specs_of(fx))
    fx["expected"]["design_sum"] = float(out.design.sum())
    fx["expected"]["changed_cells"] = int((out.design != existing).sum())
    (FIXTURES / name).write_text(json.dumps(fx, indent=1) + "\n")
    print(name, fx["expected"]["design_sum"], fx["expected"]["changed_cells"])
