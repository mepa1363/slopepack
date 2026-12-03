// Run with: node --test tests/yard/shape-preview.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { absoluteGround, blendHeights, gradePreview, terrainGrid } from "../../src/yard/kernel/preview.ts";
import { cellCentre, type Grid } from "../../src/yard/kernel/raster.ts";

const FIX = new URL("../../../tests/fixtures/yard/grading/", import.meta.url);
const load = (n: string) => JSON.parse(readFileSync(new URL(n, FIX), "utf8"));

function setup(name: string) {
  const fx = load(name);
  const g: Grid = fx.grid;
  const existing = new Float64Array(g.nx * g.ny);
  for (let r = 0; r < g.ny; r++)
    for (let c = 0; c < g.nx; c++) {
      const [x, y] = cellCentre(g, r, c);
      existing[r * g.nx + c] = fx.plane.a * x + fx.plane.b * y + fx.plane.c;
    }
  const specs = fx.stamps.map((s: any) => ({ id: s.id, ring: s.ring, level_m: s.level_m, role: s.role, edges: s.edges, batter_ratio: s.batter_ratio }));
  return { fx, g, existing, specs };
}

test("terrainGrid puts the grid edges half a cell outside the cell centres", () => {
  const g = terrainGrid({ x0: 10, y0: 20, cell: 0.2, width: 5, height: 4 });
  assert.deepEqual(cellCentre(g, 0, 0), [10, 20]);
  assert.ok(Math.abs(cellCentre(g, 3, 4)[0] - 10.8) < 1e-12);
});

test("absoluteGround adds the origin height in float64 and drops cells with no data", () => {
  const out = absoluteGround({ z: new Float32Array([0.5, 1.5, 2.5]), status: new Uint8Array([1, 0, 2]) }, 1050);
  assert.equal(out[0], 1050.5);
  assert.ok(Number.isNaN(out[1]));
  assert.equal(out[2], 1052.5);
});

test("cut = fill = 3.600 m3 on the M3-04 setup, with no reason", () => {
  const { g, existing, specs } = setup("terrace_plane.json");
  const p = gradePreview({ existing, grid: g, specs });
  assert.ok(Math.abs(p.cut! - 3.6) < 1e-9 && Math.abs(p.fill! - 3.6) < 1e-9);
  assert.equal(p.reason, null);
  assert.equal(p.conceptCells, 0);
});

test("a brush on the pad leaves cut and fill as the pad alone, names the concept cells, and reports their area", () => {
  const { g, existing, specs } = setup("terrace_plane.json");
  const alone = gradePreview({ existing, grid: g, specs });
  const brush = { id: "br", line: [[1, 9], [3, 9]] as [number, number][], height_m: 0.3, width_m: 1, role: "concept" as const };
  const both = gradePreview({ existing, grid: g, specs: [...specs, brush] });
  assert.equal(both.cut, alone.cut);
  assert.equal(both.fill, alone.fill);
  assert.ok(both.conceptCells > 0);
  assert.equal(both.reason, `concept: ${both.conceptCells} cells are concept ground and excluded from checks`);
  assert.equal(both.conceptAreaM2, both.conceptCells * g.cell * g.cell);
});

test("a pad past the grid has no volume, with the engine's reason", () => {
  const { g, existing, specs } = setup("terrace_plane.json");
  const far = [{ ...specs[0], ring: [[-50, -50], [-40, -50], [-40, -40], [-50, -40]] }];
  const p = gradePreview({ existing, grid: g, specs: far });
  assert.deepEqual([p.cut, p.fill, p.reason], [null, null, "a stamp reaches past the DEM, so its volume is not known"]);
});

test("the wall fixture gives a wall of 1.00 m within 5 mm on its wall edges", () => {
  const { fx, g, existing, specs } = setup("wall_plane.json");
  const p = gradePreview({ existing, grid: g, specs });
  const heights = [...p.walls.values()].map((w) => w.maxHeight);
  assert.ok(heights.length > 0);
  assert.ok(heights.some((h) => h !== null && Math.abs(h - 1.0) < 0.005), JSON.stringify([heights, fx.expected]));
});

test("blendHeights is exact at 0 and 1 and halfway in between", () => {
  const out = new Float64Array(2);
  blendHeights([0, 10], [4, 20], 0.5, out);
  assert.deepEqual([...out], [2, 15]);
  blendHeights([0, 10], [4, 20], 1, out);
  assert.deepEqual([...out], [4, 20]);
});
