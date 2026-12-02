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

test("terrace: inside cells are exactly the level, outside cells unchanged (shared fixture)", () => {
  const fx = load("terrace_plane.json");
  const g: Grid = fx.grid;
  const existing = planeOf(fx, g);
  const specs: TerraceSpec[] = fx.stamps.map((s: any) => ({
    id: s.id, ring: s.ring, level_m: s.level_m, role: s.role,
  }));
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
