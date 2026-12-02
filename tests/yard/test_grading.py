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
