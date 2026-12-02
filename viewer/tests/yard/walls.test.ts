// Run with: node --test tests/yard/walls.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { wallHeightsPreview } from "../../src/yard/kernel/walls.ts";
import { cellCentre, type Grid } from "../../src/yard/kernel/raster.ts";
import type { TerraceSpec } from "../../src/yard/kernel/stamps.ts";

const FIX = new URL("../../../tests/fixtures/yard/", import.meta.url);
const load = (name: string) => JSON.parse(readFileSync(new URL(name, FIX), "utf8"));
const tol = load("tolerances.json");

test("preview wall heights equal the engine within 5 mm (plan M3-05: 1.00 m and 1.40 m)", () => {
  const fx = load("grading/wall_plane.json");
  const g: Grid = fx.grid;
  const existing = new Float64Array(g.nx * g.ny);
  for (let r = 0; r < g.ny; r++)
    for (let c = 0; c < g.nx; c++) {
      const [x, y] = cellCentre(g, r, c);
      existing[r * g.nx + c] = fx.plane.a * x + fx.plane.b * y + fx.plane.c;
    }
  for (const cs of fx.cases) {
    const t = fx.stamps.map((s: any): TerraceSpec => ({ id: s.id, ring: s.ring, level_m: cs.level_m, role: s.role, edges: s.edges }));
    const w = wallHeightsPreview(existing, g, t, fx.wall_line);
    assert.ok(Math.abs((w.maxHeight as number) - cs.height_m) <= tol.wall_m, `${cs.level_m}: ${w.maxHeight}`);
    assert.equal(w.unknown, 0);
    assert.equal(w.samples.length, 33);
    for (const smp of w.samples) assert.ok(Math.abs((smp.height as number) - cs.per_sample_m) <= tol.wall_m, `${cs.level_m} @ ${smp.chainage}`);
    assert.equal(w.length, 8);
  }
});

test("no ground data under the wall gives unknown samples, never a height", () => {
  const g: Grid = { x0: 0, yTop: 4, cell: 1, nx: 4, ny: 4 };
  const w = wallHeightsPreview(new Float64Array(16).fill(NaN), g, [], [[1, 2], [3, 2]]);
  assert.equal(w.maxHeight, null);
  assert.equal(w.unknown, w.samples.length);
});
