"""Grading stamps rasterised on a height grid (spec 5, plan M3). Exact answers on a plane."""

import json
from pathlib import Path

import numpy as np
import pytest

from slopepack.grading import Grid, TerraceSpec, cut_fill_design, rasterize_stamps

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


def surface_of(fx: dict, grid: Grid):
    from affine import Affine

    from slopepack.design import Sigmas, Surface

    z = plane(fx, grid)
    return Surface(
        z=z,
        mask=np.ones(z.shape, dtype=int),
        transform=Affine(grid.cell, 0, grid.x0, 0, -grid.cell, grid.y_top),
        sigmas=Sigmas(0.05, 0.03, 0.15, 0.08),
    )


def test_cut_and_fill_are_exactly_3_600_m3_and_match_the_engine_terrace_volume():
    from shapely.geometry import Polygon as ShapelyPolygon

    from slopepack.design import cut_fill
    from slopepack.options import Terrace

    fx = load("terrace_plane.json")
    grid = grid_of(fx)
    surface = surface_of(fx, grid)
    spec = specs_of(fx)[0]
    out = rasterize_stamps(surface.z, grid, [spec])
    got = cut_fill_design(surface, out.design, out.role, out.daylit)
    assert abs(got.cut - fx["expected"]["cut_m3"]) < 1e-9
    assert abs(got.fill - fx["expected"]["fill_m3"]) < 1e-9
    # the same pad run through the engine's polygon method gives the same value and range
    ref = cut_fill(
        surface, Terrace("T", 1, "A", spec.level_m, "lawn", ShapelyPolygon(spec.ring)), None
    )
    assert abs(got.cut - ref.cut) < 1e-9 and abs(got.fill - ref.fill) < 1e-9
    assert np.allclose(got.cut_range, ref.cut_range, atol=1e-9)
    assert np.allclose(got.fill_range, ref.fill_range, atol=1e-9)


def test_concept_cells_are_excluded_from_cut_and_fill_with_the_reason():

    fx = load("terrace_plane.json")
    grid = grid_of(fx)
    surface = surface_of(fx, grid)
    spec = specs_of(fx)[0]
    concept = TerraceSpec(id="c", ring=spec.ring, level_m=spec.level_m, role="concept")
    out = rasterize_stamps(surface.z, grid, [concept])
    got = cut_fill_design(surface, out.design, out.role, out.daylit)
    assert (got.cut, got.fill) == (0.0, 0.0)
    assert got.details["concept_cells"] == 600 and got.reason.startswith("concept")


def test_engine_values_recorded_in_the_shared_fixtures_are_current():
    """The TS preview is held to these recorded engine values (cutfill.test.ts)."""
    tol = json.loads((FIXTURES.parent / "tolerances.json").read_text())

    for name in ("terrace_plane.json", "batter_flat.json"):
        fx = load(name)
        grid = grid_of(fx)
        surface = surface_of(fx, grid)
        out = rasterize_stamps(surface.z, grid, specs_of(fx))
        got = cut_fill_design(surface, out.design, out.role, out.daylit)
        assert abs(got.cut - fx["expected"]["engine_cut_m3"]) < tol["exact"]
        assert abs(got.fill - fx["expected"]["engine_fill_m3"]) < tol["exact"]


def test_a_batter_that_never_daylights_makes_cut_fill_unknown():
    fx = load("batter_steep.json")
    grid = grid_of(fx)
    surface = surface_of(fx, grid)
    out = rasterize_stamps(surface.z, grid, specs_of(fx))
    got = cut_fill_design(surface, out.design, out.role, out.daylit)
    assert got.cut is None and got.fill is None and "does not reach" in got.reason


def _rule(status: str = "default", value: float = 1.2):
    from slopepack.rules_model import RuleValue

    return RuleValue(value=value, status=status, source="test")


def _terraces_at(fx: dict, level: float) -> list[TerraceSpec]:
    s = specs_of(fx)[0]
    return [TerraceSpec(id=s.id, ring=s.ring, level_m=level, role=s.role, edges=s.edges)]


def test_wall_height_and_permit_rule_pass_then_fail():
    from slopepack.grading import wall_report

    fx = load("wall_plane.json")
    surface = surface_of(fx, grid_of(fx))
    line = [tuple(p) for p in fx["wall_line"]]
    for case in fx["cases"]:
        rep = wall_report(surface, line, _terraces_at(fx, case["level_m"]), _rule())
        assert abs(rep.result.max_height - case["height_m"]) < 1e-9
        assert rep.status == case["status"]
        assert rep.rule_status == "default"
        if "label" in case:
            assert rep.label == case["label"]


def test_placeholder_rule_never_passes():
    from slopepack.grading import wall_report

    fx = load("wall_plane.json")
    surface = surface_of(fx, grid_of(fx))
    line = [tuple(p) for p in fx["wall_line"]]
    rep = wall_report(surface, line, _terraces_at(fx, 1.0), _rule("placeholder"))
    assert rep.status == "unknown" and "placeholder" in rep.reason


def test_terrace_wall_edges_become_derived_walls():
    from slopepack.grading import terrace_walls

    fx = load("wall_plane.json")
    spec = _terraces_at(fx, 1.0)[0]
    walls = terrace_walls(spec)
    assert [w.id for w in walls] == ["t1:e0", "t1:e1", "t1:e2", "t1:e3"]
    assert walls[0].line == [(-4, 0), (4, 0)]
    batter = TerraceSpec(id="t1", ring=spec.ring, level_m=1.0, edges="bwbw")
    assert [w.id for w in terrace_walls(batter)] == ["t1:e1", "t1:e3"]


def test_every_wall_sample_equals_the_step_including_the_two_ends():
    from slopepack.grading import wall_report

    fx = load("wall_plane.json")
    surface = surface_of(fx, grid_of(fx))
    line = [tuple(p) for p in fx["wall_line"]]
    for case in fx["cases"]:
        rep = wall_report(surface, line, _terraces_at(fx, case["level_m"]), _rule())
        heights = [h for _, h, _ in rep.result.samples]
        assert len(heights) == 33 and rep.result.unknown == 0
        assert all(abs(h - case["per_sample_m"]) < 1e-9 for h in heights)


def test_a_height_within_two_sigma_of_the_rule_is_unknown_not_a_guess():
    from slopepack.grading import wall_report

    fx = load("wall_plane.json")
    surface = surface_of(fx, grid_of(fx))
    line = [tuple(p) for p in fx["wall_line"]]
    rep = wall_report(surface, line, _terraces_at(fx, fx["band_case"]["level_m"]), _rule())
    assert rep.status == "unknown" and rep.label is None


def test_placeholder_rule_gives_an_indicative_result_but_never_a_pass_or_fail():
    from slopepack.grading import wall_report

    fx = load("wall_plane.json")
    surface = surface_of(fx, grid_of(fx))
    line = [tuple(p) for p in fx["wall_line"]]
    low = wall_report(surface, line, _terraces_at(fx, 1.0), _rule("placeholder"))
    tall = wall_report(surface, line, _terraces_at(fx, 1.4), _rule("placeholder"))
    assert (low.status, low.indicative) == ("unknown", "pass")
    assert (tall.status, tall.indicative, tall.label) == ("unknown", "fail", None)
    assert "rules.retaining_wall.permit_height_m" in tall.prov


def test_no_data_under_the_wall_is_unknown():
    from slopepack.grading import wall_report

    fx = load("wall_plane.json")
    surface = surface_of(fx, grid_of(fx))
    rep = wall_report(surface, [(-4.0, -50.0), (4.0, -50.0)], [], _rule())
    assert rep.status == "unknown" and rep.result.max_height is None


def test_a_concept_terrace_has_no_walls_and_feeds_no_check():
    from slopepack.grading import terrace_walls, wall_report

    fx = load("wall_plane.json")
    surface = surface_of(fx, grid_of(fx))
    s = specs_of(fx)[0]
    concept = TerraceSpec(s.id, s.ring, 1.4, role="concept", edges="wwww")
    assert terrace_walls(concept) == []
    line = [tuple(p) for p in fx["wall_line"]]
    rep = wall_report(surface, line, [concept], _rule())
    assert rep.result.max_height == 0.0  # concept is ignored: nothing to retain, not a guess


def test_step_layout_1_02_m_rise_gives_six_risers_of_0_170_and_five_treads():
    from slopepack.grading import step_layout

    lay = step_layout(1.02, max_riser_m=0.17, tread_m=0.30)
    assert lay.risers == 6
    assert round(lay.riser_m, 3) == 0.170
    assert lay.treads == 5
    assert abs(lay.run_m - 1.50) < 1e-9
    assert lay.landings == 0
    assert step_layout(1.02, 0.17, 0.30, landing_every_n=4).landings == 1  # after riser 4 only
    assert step_layout(-1.02, 0.17, 0.30).risers == 6  # direction does not matter
    assert step_layout(0.0, 0.17, 0.30).risers == 0


def test_riser_rule_chip_is_unknown_while_the_rule_is_a_placeholder():
    from slopepack.grading import step_layout, steps_status

    lay = step_layout(1.02, 0.17, 0.30)
    assert steps_status(lay, _rule("placeholder", 0.17)) == "unknown"
    assert steps_status(lay, _rule("default", 0.17)) == "pass"
    assert steps_status(lay, _rule("default", 0.16)) == "fail"


def test_steps_stamp_rise_comes_from_the_design_raster_ends():
    from slopepack.grading import StepsSpec, steps_report

    fx = load("terrace_plane.json")  # z = 0.2 y
    grid = grid_of(fx)
    z = plane(fx, grid)
    spec = StepsSpec(id="s", line=[(0.0, 6.0), (0.0, 11.1)], max_riser_m=0.17, tread_m=0.30)
    rep = steps_report(z, grid, spec, _rule("placeholder", 0.17))
    assert abs(rep.rise_m - 1.02) < 1e-9 and rep.layout.risers == 6
    assert rep.status == "unknown" and rep.rule_status == "placeholder"
    assert rep.indicative == "pass" and "rules.steps.max_riser_m" in rep.prov
    concept = StepsSpec(id="s", line=spec.line, max_riser_m=0.17, tread_m=0.30, role="concept")
    assert steps_report(z, grid, concept, _rule("default", 0.17)).status == "unknown"
    off_grid = StepsSpec(id="s", line=[(0.0, 6.0), (0.0, 500.0)], max_riser_m=0.17, tread_m=0.30)
    r = steps_report(z, grid, off_grid, _rule("default", 0.17))
    assert r.status == "unknown" and r.rise_m is None and "no design height" in r.reason


def test_nan_rise_is_refused_not_zero_risers():
    import pytest

    from slopepack.grading import step_layout

    for bad in ((float("nan"), 0.17, 0.3), (1.0, float("nan"), 0.3), (1.0, 0.17, float("nan"))):
        with pytest.raises(ValueError):
            step_layout(*bad)


def test_step_layout_matches_the_shared_fixture():
    from slopepack.grading import step_layout

    for c in load("steps.json")["cases"]:
        lay = step_layout(c["rise_m"], c["max_riser_m"], c["tread_m"], c["landing_every_n"])
        assert (lay.risers, lay.treads, lay.landings) == (c["risers"], c["treads"], c["landings"])
        assert abs(lay.riser_m - c["riser_m"]) < 1e-9 and abs(lay.run_m - c["run_m"]) < 1e-9


def _path_spec(c: dict, regrade: bool = False):
    from slopepack.grading import PathSpec

    return PathSpec(
        id=c.get("name", "p"),
        line=[tuple(p) for p in c["line"]],
        width_m=c["width_m"],
        max_cross_slope_pct=c.get("max_cross_slope_pct", 2.0),
        max_long_slope_pct=c.get("max_long_slope_pct"),
        regrade=regrade,
    )


def test_path_slopes_on_the_20_percent_plane_are_exact():
    from slopepack.grading import path_slopes

    fx = load("path_plane.json")
    grid = grid_of(fx)
    z = plane(fx, grid)
    for c in fx["cases"]:
        r = path_slopes(z, grid, _path_spec(c))
        assert abs(r.cross_pct_max - c["cross_pct"]) < 1e-9, c["name"]
        assert abs(r.long_pct_max - c["long_pct"]) < 1e-9, c["name"]
        assert r.over_target is c["over_target"], c["name"]
        assert r.unknown == 0
        if "over_stretches" in c:
            assert [list(s) for s in r.over_stretches] == [
                [pytest.approx(a), pytest.approx(b)] for a, b in c["over_stretches"]
            ]


def test_regrading_a_path_flattens_the_cross_slope_to_zero():
    from slopepack.grading import path_slopes

    fx = load("path_plane.json")
    grid = grid_of(fx)
    existing = plane(fx, grid)
    c = {**fx["regrade"], "name": "regraded"}
    spec = _path_spec(c, regrade=True)
    out = rasterize_stamps(existing, grid, [spec])
    assert path_slopes(existing, grid, spec).cross_pct_max > 19.0
    r = path_slopes(out.design, grid, spec)
    assert r.cross_pct_max < 1e-9 and r.over_target is False
    ribbon = out.owner == 0
    assert ribbon.sum() > 0 and np.allclose(out.design[ribbon], c["ribbon_height_m"], atol=1e-9)
    assert np.array_equal(out.design[~ribbon], existing[~ribbon])


def test_path_over_ground_without_data_is_unknown_not_zero():
    from slopepack.grading import path_slopes

    fx = load("path_plane.json")
    grid = grid_of(fx)
    r = path_slopes(np.full((grid.ny, grid.nx), np.nan), grid, _path_spec(fx["cases"][0]))
    assert r.unknown > 0 and r.cross_pct_max is None and r.over_target is None


def test_regrading_a_diagonal_path_cuts_the_cross_slope_to_a_fraction():
    from slopepack.grading import path_slopes

    fx = load("path_plane.json")
    grid = grid_of(fx)
    existing = plane(fx, grid)
    d = {**fx["regrade_diagonal"], "name": "diag"}
    spec = _path_spec(d, regrade=True)
    before = path_slopes(existing, grid, spec).cross_pct_max
    after = path_slopes(rasterize_stamps(existing, grid, [spec]).design, grid, spec).cross_pct_max
    assert before > 10.0 and after < before * d["max_ratio_after_before"]


def test_regrade_reads_the_design_so_far_not_the_original_ground():
    fx = load("path_plane.json")
    grid = grid_of(fx)
    existing = plane(fx, grid)
    pad = fx["regrade_after_pad"]["pad"]
    spec = _path_spec({**fx["regrade_after_pad"], "name": "p"}, regrade=True)
    out = rasterize_stamps(
        existing,
        grid,
        [TerraceSpec(pad["id"], [tuple(p) for p in pad["ring"]], pad["level_m"]), spec],
    )
    ribbon = out.owner == 1
    assert ribbon.sum() > 0 and np.allclose(out.design[ribbon], pad["level_m"], atol=1e-9)


def test_a_partly_unmeasured_path_is_never_reported_as_within_target():
    from slopepack.grading import path_slopes

    fx = load("path_plane.json")
    grid = grid_of(fx)
    z = plane(fx, grid)
    c = {**fx["cases"][1], "line": [[0, 3], [0, 500]]}  # runs off the grid
    r = path_slopes(z, grid, _path_spec(c))
    assert r.unknown > 0
    assert r.over_target is not False


def _berm_specs(fx: dict, height: float | None = None):
    from slopepack.grading import BermSpec

    return [
        BermSpec(
            id=s["id"],
            line=[tuple(p) for p in s["line"]],
            height_m=s["height_m"] if height is None else height,
            width_m=s["width_m"],
            role=s["role"],
        )
        for s in fx["stamps"]
    ]


def test_berm_cosine_profile_centre_edge_and_beyond():
    fx = load("berm_flat.json")
    grid = grid_of(fx)
    out = rasterize_stamps(plane(fx, grid), grid, _berm_specs(fx))
    e = fx["expected"]
    assert abs(probe(grid, out.design, e["centre"]["x"], e["centre"]["y"]) - 0.5) < 1e-9
    for p in e["probes"]:
        assert abs(probe(grid, out.design, p["x"], p["y"]) - p["design"]) < 1e-9, p
    end = e["ends_open"]
    assert abs(probe(grid, out.design, end["x"], end["y"]) - end["design"]) < 1e-9
    assert np.all(out.design >= 0.0) and np.all(out.design <= 0.5)


def test_swale_is_the_same_profile_dug_down():
    fx = load("berm_flat.json")
    grid = grid_of(fx)
    out = rasterize_stamps(plane(fx, grid), grid, _berm_specs(fx, height=-0.5))
    assert abs(probe(grid, out.design, 0.1, 5.1) - fx["expected"]["swale_centre"]) < 1e-9
    assert np.all(out.design <= 0.0)


def test_berm_volume_counts_as_fill_and_swale_as_cut():
    from slopepack.grading import cut_fill_design

    fx = load("berm_flat.json")
    grid = grid_of(fx)
    surface = surface_of(fx, grid)
    berm = rasterize_stamps(surface.z, grid, _berm_specs(fx))
    v = cut_fill_design(surface, berm.design, berm.role, berm.daylit)
    assert v.cut == 0.0 and v.fill > 0.0
    swale = rasterize_stamps(surface.z, grid, _berm_specs(fx, height=-0.5))
    w = cut_fill_design(surface, swale.design, swale.role, swale.daylit)
    assert w.fill == 0.0 and abs(w.cut - v.fill) < 1e-9


def test_berm_whole_raster_checksum_matches_the_shared_fixture():
    fx = load("berm_flat.json")
    grid = grid_of(fx)
    out = rasterize_stamps(plane(fx, grid), grid, _berm_specs(fx))
    assert abs(float(out.design.sum()) - fx["expected"]["design_sum"]) < 1e-9
    assert int((abs(out.design) > 1e-9).sum()) == fx["expected"]["changed_cells"]


def test_a_berm_listed_before_a_pad_still_adds_on_top_of_it():
    fx = load("berm_flat.json")
    grid = grid_of(fx)
    oc = fx["expected"]["order_case"]
    pad = TerraceSpec(oc["pad"]["id"], [tuple(p) for p in oc["pad"]["ring"]], oc["pad"]["level_m"])
    out = rasterize_stamps(plane(fx, grid), grid, [*_berm_specs(fx), pad])
    assert (
        abs(probe(grid, out.design, oc["probe"]["x"], oc["probe"]["y"]) - oc["probe"]["design"])
        < 1e-9
    )


def test_a_concept_berm_is_excluded_from_cut_and_fill():
    from slopepack.grading import BermSpec, cut_fill_design

    fx = load("berm_flat.json")
    grid = grid_of(fx)
    surface = surface_of(fx, grid)
    s = _berm_specs(fx)[0]
    concept = BermSpec(s.id, s.line, s.height_m, s.width_m, role="concept")
    out = rasterize_stamps(surface.z, grid, [concept])
    v = cut_fill_design(surface, out.design, out.role, out.daylit)
    assert (v.cut, v.fill) == (0.0, 0.0) and v.details["concept_cells"] > 0
