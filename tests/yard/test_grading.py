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
