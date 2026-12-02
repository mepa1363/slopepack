// M2-01: the CPU height mirror and the grid plan of the GPU terrain, on synthetic ground with exact answers.
import test from "node:test";
import assert from "node:assert/strict";
import type { Terrain } from "../../src/pack.ts";
import { buildGroundMirror, pickGround, pickDown } from "../../src/yard/interact/raycast.ts";
import { planTerrainGrid } from "../../src/yard/render/terrain-grid.ts";

/** z = 0.2 * north on a 0.2 m grid: x in [0, 10], north in [0, 10], row 0 is the northern edge (y0 = 10). */
export function planeTerrain(n = 51, cell = 0.2, hole?: number): Terrain {
  const z = new Float32Array(n * n), status = new Uint8Array(n * n).fill(1);
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) z[r * n + c] = 0.2 * (10 - r * cell);
  if (hole !== undefined) { z[hole] = NaN; status[hole] = 0; }
  const zeros = new Float32Array(n * n);
  return { width: n, height: n, cell, x0: 0, y0: 10, z, status, deriveStatus: new Uint8Array(n * n).fill(1),
    flowStatus: new Uint8Array(n * n).fill(1), slope: new Float32Array(n * n).fill(20), aspect: zeros,
    flowDir: zeros, flowAcc: zeros };
}

test("a ray straight down at (3.0, 7.0) lands at z = 1.400 on the z = 0.2*y plane", () => {
  const mirror = buildGroundMirror(planeTerrain());
  const hit = pickDown(mirror, 3.0, 7.0)!;
  assert.ok(hit);
  assert.ok(Math.abs(hit.h - 1.4) <= 0.001, String(hit.h));
});

test("pickGround reports east and north in projected metres, not three.js axes", () => {
  const mirror = buildGroundMirror(planeTerrain());
  // From above and to the south-west, looking at the ground point (3, 7, 1.4): east 3, north 7.
  const origin = { x: 1, y: 6, z: -3 }; // three coordinates: x east, y up, z = -north
  const target = { x: 3, y: 1.4, z: -7 };
  const dir = { x: target.x - origin.x, y: target.y - origin.y, z: target.z - origin.z };
  const hit = pickGround(mirror, origin, dir)!;
  assert.ok(hit);
  assert.ok(Math.abs(hit.x - 3) < 1e-4 && Math.abs(hit.y - 7) < 1e-4 && Math.abs(hit.h - 1.4) < 1e-4, JSON.stringify(hit));
});

test("a cell with no data has no triangles: a ray over the hole misses, its neighbours hit", () => {
  const n = 51, hole = 25 * n + 25; // east 5.0, north 5.0
  const mirror = buildGroundMirror(planeTerrain(n, 0.2, hole));
  assert.equal(pickDown(mirror, 5.0, 5.0), null);
  assert.ok(pickDown(mirror, 2.0, 2.0));
});

test("off the grid is a miss, never a height of zero", () => {
  const mirror = buildGroundMirror(planeTerrain());
  assert.equal(pickDown(mirror, -1, 5), null);
  assert.equal(pickDown(mirror, 5, 11), null);
});

test("the grid plan caps vertices per side and keeps both edges of the extent", () => {
  const plan = planTerrainGrid(600, 600, 256);
  assert.equal(plan.nx, 256);
  assert.equal(plan.ny, 256);
  assert.equal(plan.cols[0], 0);
  assert.equal(plan.cols[255], 599);
  assert.ok(plan.cols.every((c, i) => i === 0 || c > plan.cols[i - 1]!), "strictly increasing");
  const small = planTerrainGrid(51, 51, 256);
  assert.equal(small.nx, 51);
  assert.deepEqual([...small.cols.slice(0, 3)], [0, 1, 2]);
});
