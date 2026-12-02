// Run with: node --test tests/yard/stamps.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { rasterizeStamps, type TerraceSpec } from "../../src/yard/kernel/stamps.ts";
import { cellCentre, type Grid } from "../../src/yard/kernel/raster.ts";

const FIX = new URL("../../../tests/fixtures/yard/grading/", import.meta.url);
const load = (name: string) => JSON.parse(readFileSync(new URL(name, FIX), "utf8"));

function planeOf(fx: any, g: Grid): Float64Array {
  const z = new Float64Array(g.nx * g.ny);
  for (let r = 0; r < g.ny; r++)
    for (let c = 0; c < g.nx; c++) {
      const [x, y] = cellCentre(g, r, c);
      z[r * g.nx + c] = fx.plane.a * x + fx.plane.b * y + fx.plane.c;
    }
  return z;
}

const specsOf = (fx: any): TerraceSpec[] =>
  fx.stamps.map((s: any) => ({
    id: s.id, ring: s.ring, level_m: s.level_m, role: s.role, edges: s.edges, batter_ratio: s.batter_ratio,
  }));

function probe(g: Grid, z: ArrayLike<number>, x: number, y: number): number {
  const col = Math.round((x - g.x0) / g.cell - 0.5);
  const row = Math.round((g.yTop - y) / g.cell - 0.5);
  return z[row * g.nx + col];
}

test("terrace: inside cells are exactly the level, outside cells unchanged (shared fixture)", () => {
  const fx = load("terrace_plane.json");
  const g: Grid = fx.grid;
  const existing = planeOf(fx, g);
  const specs = specsOf(fx);
  const out = rasterizeStamps(existing, g, specs);
  let inside = 0;
  for (let i = 0; i < existing.length; i++) {
    if (out.owner[i] === 0) {
      inside++;
      assert.equal(out.design[i], fx.expected.level_m);
      assert.equal(out.role[i], 1);
    } else {
      assert.equal(out.design[i], existing[i]);
      assert.equal(out.role[i], 0);
    }
  }
  assert.equal(inside, fx.expected.inside_cells);
});

test("concept goes last; designed overlaps follow document order (shared fixture)", () => {
  const fx = load("overlap_order.json");
  const g: Grid = fx.grid;
  const out = rasterizeStamps(planeOf(fx, g), g, specsOf(fx));
  const count = (a: ArrayLike<number>, v: number) => Array.from(a).filter((x) => x === v).length;
  for (const [k, n] of Object.entries(fx.expected.owner_counts)) assert.equal(count(out.owner, Number(k)), n);
  assert.equal(count(out.role, 2), fx.expected.role_counts.concept);
  assert.equal(count(out.role, 1), fx.expected.role_counts.designed);
  for (const p of fx.expected.probes) {
    assert.equal(probe(g, out.design, p.x, p.y), p.design);
    assert.equal(probe(g, out.owner, p.x, p.y), p.owner);
    assert.equal(probe(g, out.role, p.x, p.y), p.role);
  }
});

test("a Float32 existing raster does not round the level: design is float64", () => {
  const fx = load("terrace_plane.json");
  const g: Grid = fx.grid;
  const specs = specsOf(fx).map((s: TerraceSpec) => ({ ...s, level_m: 1050.123456 }));
  const out = rasterizeStamps(Float32Array.from(planeOf(fx, g)), g, specs);
  assert.ok(out.design instanceof Float64Array);
  const i = out.owner.findIndex((v) => v === 0);
  assert.equal(out.design[i], 1050.123456);
});

test("bad stamps are refused", () => {
  const g: Grid = { x0: 0, yTop: 10, cell: 1, nx: 10, ny: 10 };
  const z = new Float64Array(100);
  assert.throws(() => rasterizeStamps(z, g, [{ id: "t", ring: [[0, 0], [1, 1]], level_m: 1, role: "designed" }]));
  assert.throws(() => rasterizeStamps(z, g, [{ id: "t", ring: [[0, 0], [4, 0], [4, 4]], level_m: NaN, role: "designed" }]));
});

test("batter daylights at the ratio and stops at 3 m; wall edges get none (shared fixture)", () => {
  const fx = load("batter_flat.json");
  const g: Grid = fx.grid;
  const existing = planeOf(fx, g);
  const out = rasterizeStamps(existing, g, specsOf(fx));
  const e = fx.expected;
  assert.ok(Math.abs(probe(g, out.design, e.probe.x, e.probe.y) - e.probe.design) < 1e-9);
  assert.ok(probe(g, out.design, e.last_changed_x, e.midline_y) > 0);
  assert.equal(probe(g, out.design, e.first_unchanged_x, e.midline_y), 0);

  const mixed = specsOf(fx).map((s) => ({ ...s, edges: e.mixed.edges }));
  const m = rasterizeStamps(existing, g, mixed);
  assert.equal(probe(g, m.design, e.mixed.wall_side_probe.x, e.mixed.wall_side_probe.y), 0);
  assert.ok(Math.abs(probe(g, m.design, e.mixed.batter_side_probe.x, e.mixed.batter_side_probe.y) - e.mixed.batter_side_probe.design) < 1e-9);
});

test("whole-raster checksums equal the Python values in the shared fixtures (1e-9)", () => {
  for (const name of ["terrace_plane.json", "batter_flat.json"]) {
    const fx = load(name);
    const g: Grid = fx.grid;
    const existing = planeOf(fx, g);
    const out = rasterizeStamps(existing, g, specsOf(fx));
    let sum = 0;
    let changed = 0;
    for (let i = 0; i < existing.length; i++) {
      sum += out.design[i];
      if (out.design[i] !== existing[i]) changed++;
    }
    assert.ok(Math.abs(sum - fx.expected.design_sum) < 1e-9, `${name} sum ${sum} vs ${fx.expected.design_sum}`);
    assert.equal(changed, fx.expected.changed_cells, name);
  }
});

function runFx(name: string) {
  const fx = load(name);
  const g: Grid = fx.grid;
  const existing = planeOf(fx, g);
  return { fx, g, existing, out: rasterizeStamps(existing, g, specsOf(fx)) };
}

test("cut batter rises from the pad to the ground (shared fixture)", () => {
  const { fx, g, out } = runFx("batter_cut.json");
  const e = fx.expected;
  assert.ok(Math.abs(probe(g, out.design, e.probe.x, e.probe.y) - 1.5) < 1e-9);
  assert.ok(probe(g, out.design, e.last_changed_x, e.midline_y) < 2);
  assert.equal(probe(g, out.design, e.first_unchanged_x, e.midline_y), 2);
  assert.deepEqual(out.daylit, e.daylit);
});

test("a batter that never meets the ground is flagged not daylit", () => {
  const { fx, out } = runFx("batter_steep.json");
  assert.deepEqual(out.daylit, fx.expected.daylit);
});

test("a batter never overwrites another stamp's pad", () => {
  const { fx, out } = runFx("batter_two_stamps.json");
  let a = 0;
  for (let i = 0; i < out.owner.length; i++) {
    if (out.owner[i] === 0) { a++; assert.equal(out.design[i], 2); }
    if (out.owner[i] === 1) assert.equal(out.design[i], 0.5);
  }
  assert.equal(a, fx.expected.a_cells);
});

test("no-data cells stay inherited and a bad ratio is refused", () => {
  const fx = load("batter_flat.json");
  const g: Grid = fx.grid;
  const ex = planeOf(fx, g);
  const col = Math.round((-1.5 - g.x0) / g.cell - 0.5);
  const row = Math.round((g.yTop - 2.1) / g.cell - 0.5);
  ex[row * g.nx + col] = NaN;
  const out = rasterizeStamps(ex, g, specsOf(fx));
  assert.ok(Number.isNaN(out.design[row * g.nx + col]));
  assert.equal(out.role[row * g.nx + col], 0);
  for (const ratio of [0, -3, NaN])
    assert.throws(() => rasterizeStamps(planeOf(fx, g), g, [{ ...specsOf(fx)[0], edges: "bbbb", batter_ratio: ratio }]));
});
