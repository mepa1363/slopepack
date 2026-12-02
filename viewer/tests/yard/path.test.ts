// Run with: node --test tests/yard/path.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { pathSlopes } from "../../src/yard/kernel/path.ts";
import { rasterizeStamps, type PathSpec } from "../../src/yard/kernel/stamps.ts";
import { cellCentre, type Grid } from "../../src/yard/kernel/raster.ts";

const fx = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/grading/path_plane.json", import.meta.url), "utf8"));
const g: Grid = fx.grid;
const plane = new Float64Array(g.nx * g.ny);
for (let r = 0; r < g.ny; r++)
  for (let c = 0; c < g.nx; c++) {
    const [x, y] = cellCentre(g, r, c);
    plane[r * g.nx + c] = fx.plane.a * x + fx.plane.b * y + fx.plane.c;
  }
const spec = (c: any, regrade = false): PathSpec => ({
  id: c.name ?? "p", line: c.line, width_m: c.width_m, max_cross_slope_pct: c.max_cross_slope_pct,
  max_long_slope_pct: c.max_long_slope_pct, regrade, role: "designed",
});

test("path slopes on the 20 % plane are exact (shared fixture)", () => {
  for (const c of fx.cases) {
    const r = pathSlopes(plane, g, spec(c));
    assert.ok(Math.abs((r.cross_pct_max as number) - c.cross_pct) < 1e-9, c.name);
    assert.ok(Math.abs((r.long_pct_max as number) - c.long_pct) < 1e-9, c.name);
    assert.equal(r.over_target, c.over_target, c.name);
    assert.equal(r.unknown, 0);
    if (c.over_stretches) {
      assert.equal(r.over_stretches.length, c.over_stretches.length);
      c.over_stretches.forEach((s: number[], i: number) => s.forEach((v, j) => assert.ok(Math.abs(r.over_stretches[i][j] - v) < 1e-9)));
    }
  }
});

test("regrading flattens the cross slope; cells outside the ribbon are unchanged", () => {
  const c = { ...fx.regrade, name: "regraded" };
  const out = rasterizeStamps(plane, g, [spec(c, true)]);
  assert.ok(pathSlopes(plane, g, spec(c)).cross_pct_max! > 19);
  const r = pathSlopes(out.design, g, spec(c, true));
  assert.ok(r.cross_pct_max! < 1e-9);
  let ribbon = 0;
  for (let i = 0; i < plane.length; i++) {
    if (out.owner[i] === 0) { ribbon++; assert.ok(Math.abs(out.design[i] - c.ribbon_height_m) < 1e-9); }
    else assert.equal(out.design[i], plane[i]);
  }
  assert.ok(ribbon > 0);
});

test("no ground data is unknown, never zero", () => {
  const r = pathSlopes(new Float64Array(g.nx * g.ny).fill(NaN), g, spec(fx.cases[0]));
  assert.ok(r.unknown > 0);
  assert.equal(r.cross_pct_max, null);
  assert.equal(r.over_target, null);
});

test("regrading a diagonal path cuts the cross slope to a fraction", () => {
  const d = { ...fx.regrade_diagonal, name: "diag" };
  const s = spec(d, true);
  const before = pathSlopes(plane, g, s).cross_pct_max as number;
  const after = pathSlopes(rasterizeStamps(plane, g, [s]).design, g, s).cross_pct_max as number;
  assert.ok(before > 10 && after < before * d.max_ratio_after_before, `${before} -> ${after}`);
});

test("regrade reads the design so far, not the original ground", () => {
  const p = fx.regrade_after_pad;
  const out = rasterizeStamps(plane, g, [
    { id: p.pad.id, ring: p.pad.ring, level_m: p.pad.level_m, role: "designed" },
    spec({ ...p, name: "p" }, true),
  ]);
  let n = 0;
  for (let i = 0; i < plane.length; i++) if (out.owner[i] === 1) { n++; assert.ok(Math.abs(out.design[i] - p.pad.level_m) < 1e-9); }
  assert.ok(n > 0);
});

test("a partly unmeasured path is never reported within target", () => {
  const r = pathSlopes(plane, g, spec({ ...fx.cases[1], line: [[0, 3], [0, 500]] }));
  assert.ok(r.unknown > 0);
  assert.notEqual(r.over_target, false);
});
