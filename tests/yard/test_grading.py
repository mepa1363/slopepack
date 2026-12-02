"""Grading stamps rasterised on a height grid (spec 5, plan M3). Exact answers on a plane."""

import json
from pathlib import Path

import numpy as np

from slopepack.grading import Grid, TerraceSpec, rasterize_stamps

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "yard" / "grading"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def grid_of(fx: dict) -> Grid:
    g = fx["grid"]
    return Grid(x0=g["x0"], y_top=g["yTop"], cell=g["cell"], nx=g["nx"], ny=g["ny"])


def plane(fx: dict, grid: Grid) -> np.ndarray:
    p = fx["plane"]
    x, y = grid.centres()
    return p["a"] * x + p["b"] * y + p["c"]


def specs_of(fx: dict) -> list[TerraceSpec]:
    return [
        TerraceSpec(
            id=s["id"],
            ring=[tuple(p) for p in s["ring"]],
            level_m=s["level_m"],
            role=s["role"],
            edges=s.get("edges"),
            batter_ratio=s.get("batter_ratio", 3.0),
        )
        for s in fx["stamps"]
        if s["kind"] == "terrace"
    ]


def probe(grid: Grid, out: np.ndarray, x: float, y: float) -> float:
    col = round((x - grid.x0) / grid.cell - 0.5)
    row = round((grid.y_top - y) / grid.cell - 0.5)
    return float(out[row, col])


def test_terrace_inside_cells_equal_level_and_outside_unchanged():
    fx = load("terrace_plane.json")
    grid = grid_of(fx)
    existing = plane(fx, grid)
    out = rasterize_stamps(existing, grid, specs_of(fx))
    inside = out.owner == 0
    assert int(inside.sum()) == fx["expected"]["inside_cells"]
    assert np.all(out.design[inside] == fx["expected"]["level_m"])  # exactly 2.000
    assert np.array_equal(out.design[~inside], existing[~inside])
    assert np.all(out.role[inside] == 1) and np.all(out.role[~inside] == 0)


def test_concept_is_applied_last_and_designed_overlaps_follow_document_order():
    fx = load("overlap_order.json")
    grid = grid_of(fx)
    out = rasterize_stamps(plane(fx, grid), grid, specs_of(fx))
    e = fx["expected"]
    for k, n in e["owner_counts"].items():
        assert int((out.owner == int(k)).sum()) == n
    assert int((out.role == 2).sum()) == e["role_counts"]["concept"]
    assert int((out.role == 1).sum()) == e["role_counts"]["designed"]
    for p in e["probes"]:
        assert probe(grid, out.design, p["x"], p["y"]) == p["design"]
        assert probe(grid, out.owner, p["x"], p["y"]) == p["owner"]
        assert probe(grid, out.role, p["x"], p["y"]) == p["role"]


def test_bad_stamps_are_refused():
    import pytest

    grid = Grid(0.0, 10.0, 1.0, 10, 10)
    z = np.zeros((10, 10))
    with pytest.raises(ValueError):
        rasterize_stamps(z, grid, [TerraceSpec("t", [(0, 0), (1, 1)], 1.0)])
    with pytest.raises(ValueError):
        rasterize_stamps(z, grid, [TerraceSpec("t", [(0, 0), (4, 0), (4, 4)], float("nan"))])


def test_batter_daylights_at_the_ratio_and_stops_at_three_metres():
    fx = load("batter_flat.json")
    grid = grid_of(fx)
    existing = plane(fx, grid)
    out = rasterize_stamps(existing, grid, specs_of(fx))
    e = fx["expected"]
    pr = e["probe"]
    assert abs(probe(grid, out.design, pr["x"], pr["y"]) - pr["design"]) < 1e-9
    y = e["midline_y"]
    assert probe(grid, out.design, e["last_changed_x"], y) > 0.0
    assert probe(grid, out.design, e["first_unchanged_x"], y) == 0.0
    # batter cells are designed but own no pad cell
    assert out.role[out.design != existing].min() == 1


def test_wall_edge_has_no_batter_and_batter_edge_still_does():
    fx = load("batter_flat.json")
    grid = grid_of(fx)
    existing = plane(fx, grid)
    spec = specs_of(fx)[0]
    mixed = TerraceSpec(
        id=spec.id,
        ring=spec.ring,
        level_m=spec.level_m,
        edges=fx["expected"]["mixed"]["edges"],
        batter_ratio=spec.batter_ratio,
    )
    out = rasterize_stamps(existing, grid, [mixed])
    w = fx["expected"]["mixed"]["wall_side_probe"]
    b = fx["expected"]["mixed"]["batter_side_probe"]
    assert probe(grid, out.design, w["x"], w["y"]) == w["design"]
    assert abs(probe(grid, out.design, b["x"], b["y"]) - b["design"]) < 1e-9


def test_whole_raster_checksums_match_the_shared_fixture():
    for name in ("terrace_plane.json", "batter_flat.json"):
        fx = load(name)
        grid = grid_of(fx)
        existing = plane(fx, grid)
        out = rasterize_stamps(existing, grid, specs_of(fx))
        assert abs(float(out.design.sum()) - fx["expected"]["design_sum"]) < 1e-9
        assert int((out.design != existing).sum()) == fx["expected"]["changed_cells"]


def _run(name: str):
    fx = load(name)
    grid = grid_of(fx)
    existing = plane(fx, grid)
    return fx, grid, existing, rasterize_stamps(existing, grid, specs_of(fx))


def test_cut_batter_rises_from_the_pad_to_the_ground():
    fx, grid, _, out = _run("batter_cut.json")
    e = fx["expected"]
    assert abs(probe(grid, out.design, e["probe"]["x"], e["probe"]["y"]) - 1.5) < 1e-9
    assert probe(grid, out.design, e["last_changed_x"], e["midline_y"]) < 2.0
    assert probe(grid, out.design, e["first_unchanged_x"], e["midline_y"]) == 2.0
    assert list(out.daylit) == e["daylit"]


def test_a_batter_that_never_meets_the_ground_is_flagged_not_daylit():
    fx, _, _, out = _run("batter_steep.json")
    assert list(out.daylit) == fx["expected"]["daylit"]


def test_a_batter_never_overwrites_another_stamps_pad():
    fx, grid, _, out = _run("batter_two_stamps.json")
    assert int((out.owner == 0).sum()) == fx["expected"]["a_cells"]
    assert np.all(out.design[out.owner == 0] == 2.0)
    assert np.all(out.design[out.owner == 1] == 0.5)


def test_no_data_cells_stay_inherited_and_a_bad_ratio_is_refused():
    import pytest

    fx = load("batter_flat.json")
    grid = grid_of(fx)
    existing = plane(fx, grid)
    existing[row_of(grid, 2.1), col_of(grid, -1.5)] = np.nan
    out = rasterize_stamps(existing, grid, specs_of(fx))
    r, c = row_of(grid, 2.1), col_of(grid, -1.5)
    assert np.isnan(out.design[r, c]) and out.role[r, c] == 0
    spec = specs_of(fx)[0]
    for ratio in (0.0, -3.0, float("nan")):
        bad = TerraceSpec(spec.id, spec.ring, spec.level_m, edges="bbbb", batter_ratio=ratio)
        with pytest.raises(ValueError):
            rasterize_stamps(plane(fx, grid), grid, [bad])


def row_of(grid: Grid, y: float) -> int:
    return round((grid.y_top - y) / grid.cell - 0.5)


def col_of(grid: Grid, x: float) -> int:
    return round((x - grid.x0) / grid.cell - 0.5)
