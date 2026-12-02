// Run with: node --test tests/yard/cutfill.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { prismCutFill } from "../../src/yard/kernel/cutfill.ts";
import { rasterizeStamps } from "../../src/yard/kernel/stamps.ts";
import { cellCentre, type Grid } from "../../src/yard/kernel/raster.ts";

const FIX = new URL("../../../tests/fixtures/yard/", import.meta.url);
const load = (name: string) => JSON.parse(readFileSync(new URL(name, FIX), "utf8"));
const tol = load("tolerances.json");

function run(name: string) {
  const fx = load(`grading/${name}`);
  const g: Grid = fx.grid;
  const existing = new Float64Array(g.nx * g.ny);
  for (let r = 0; r < g.ny; r++)
    for (let c = 0; c < g.nx; c++) {
      const [x, y] = cellCentre(g, r, c);
      existing[r * g.nx + c] = fx.plane.a * x + fx.plane.b * y + fx.plane.c;
    }
  const specs = fx.stamps.map((s: any) => ({ id: s.id, ring: s.ring, level_m: s.level_m, role: s.role, edges: s.edges, batter_ratio: s.batter_ratio }));
  const out = rasterizeStamps(existing, g, specs);
  return { fx, g, existing, out };
}

test("prism sum: cut = fill = 3.600 m3 exactly (plan M3-04), equal to the engine to 1e-9", () => {
  const { fx, g, existing, out } = run("terrace_plane.json");
  const r = prismCutFill(existing, out.design, out.role, g, out.daylit);
  assert.ok(Math.abs((r.cut as number) - 3.6) < tol.exact, String(r.cut));
  assert.ok(Math.abs((r.fill as number) - 3.6) < tol.exact, String(r.fill));
  assert.ok(Math.abs((r.cut as number) - fx.expected.engine_cut_m3) < tol.exact);
  assert.ok(Math.abs((r.fill as number) - fx.expected.engine_fill_m3) < tol.exact);
});

test("batter fixture: preview equals the engine value within the 1e-9 pure-logic tolerance", () => {
  const { fx, g, existing, out } = run("batter_flat.json");
  const r = prismCutFill(existing, out.design, out.role, g, out.daylit);
  assert.ok(Math.abs((r.cut as number) - fx.expected.engine_cut_m3) < tol.exact);
  assert.ok(Math.abs((r.fill as number) - fx.expected.engine_fill_m3) < tol.exact);
});

test("concept cells are excluded: a brush-only draft gives cut = fill = 0", () => {
  const { fx, g, existing } = run("terrace_plane.json");
  const concept = fx.stamps.map((s: any) => ({ id: s.id, ring: s.ring, level_m: s.level_m, role: "concept" }));
  const out = rasterizeStamps(existing, g, concept);
  const r = prismCutFill(existing, out.design, out.role, g, out.daylit);
  assert.deepEqual([r.cut, r.fill, r.conceptCells], [0, 0, 600]);
});

test("a batter that never daylights, or a no-data cell, gives unknown like the engine", () => {
  const steep = run("batter_steep.json");
  const r = prismCutFill(steep.existing, steep.out.design, steep.out.role, steep.g, steep.out.daylit);
  assert.deepEqual([r.cut, r.fill], [null, null]);
  assert.match(r.reason as string, /does not reach/);

  const { g, existing, out } = run("terrace_plane.json");
  const holey = existing.slice();
  holey[out.owner.findIndex((v) => v === 0)] = NaN;
  const h = prismCutFill(holey, out.design, out.role, g, out.daylit);
  assert.deepEqual([h.cut, h.fill], [null, null]);
  assert.match(h.reason as string, /no data/);
});
