// M2-08: point-to-point measurement on the full-resolution Terrain, with exact answers.
import test from "node:test";
import assert from "node:assert/strict";
import { measure } from "../../src/yard/interact/measure.ts";
import { planeTerrain } from "./terrain.test.ts";

test("on z = 0.2*north from (0,0) to (0,10): 10.00 m, dh 2.00 m, slope 20.0 %", () => {
  const m = measure(planeTerrain(), { x: 0, y: 0 }, { x: 0, y: 10 }, 0.15);
  assert.equal(m.status, "ok");
  if (m.status !== "ok") return;
  assert.ok(Math.abs(m.horizontalM - 10) < 0.005, String(m.horizontalM));
  assert.ok(Math.abs(m.deltaHM - 2) < 0.005, String(m.deltaHM));
  assert.ok(Math.abs(m.slopePct - 20) < 0.05, String(m.slopePct));
  assert.equal(m.sigmaDeltaHM, Math.sqrt(0.15 ** 2 + 0.15 ** 2));
  assert.ok(Math.abs(m.sigmaSlopePct - (m.sigmaDeltaHM / 10) * 100) < 1e-9);
  assert.equal(m.basis, "measured");
});

test("downhill gives a negative height difference and the same slope magnitude", () => {
  const m = measure(planeTerrain(), { x: 0, y: 10 }, { x: 0, y: 0 }, 0.15);
  assert.ok(m.status === "ok" && Math.abs(m.deltaHM + 2) < 0.005 && Math.abs(m.slopePct - 20) < 0.05);
});

test("a point off the terrain is unknown with a reason, never zero", () => {
  const m = measure(planeTerrain(), { x: 0, y: 0 }, { x: 50, y: 0 }, 0.15);
  assert.equal(m.status, "unknown");
  if (m.status === "unknown") assert.match(m.reason, /Point B is outside the terrain/);
});

test("a point on a cell with no data is unknown, and so is a missing sigma", () => {
  const n = 51;
  assert.equal(measure(planeTerrain(n, 0.2, 25 * n + 25), { x: 0, y: 0 }, { x: 5, y: 5 }, 0.15).status, "unknown");
  assert.equal(measure(planeTerrain(), { x: 0, y: 0 }, { x: 0, y: 10 }, null).status, "unknown");
});

test("two identical points have no slope: unknown, not NaN", () => {
  assert.equal(measure(planeTerrain(), { x: 3, y: 3 }, { x: 3, y: 3 }, 0.15).status, "unknown");
});

/** z = 0.5*east + 0.2*north on the same grid, to check the bilinear weights off the nodes. */
function tilted(statusAt?: Record<number, number>): ReturnType<typeof planeTerrain> {
  const t = planeTerrain();
  for (let r = 0; r < 51; r++) for (let c = 0; c < 51; c++) t.z[r * 51 + c] = 0.5 * (c * 0.2) + 0.2 * (10 - r * 0.2);
  for (const [i, v] of Object.entries(statusAt ?? {})) t.status[Number(i)] = v;
  return t;
}

test("between nodes the bilinear height is exact on a tilted plane (east 3.07, north 7.13)", () => {
  const m = measure(tilted(), { x: 3.07, y: 7.13 }, { x: 9.99, y: 0.01 }, 0.15);
  assert.ok(m.status === "ok");
  if (m.status !== "ok") return;
  assert.ok(Math.abs(m.fromRelH - (0.5 * 3.07 + 0.2 * 7.13)) < 1e-4, String(m.fromRelH));
  assert.ok(Math.abs(m.toRelH - (0.5 * 9.99 + 0.2 * 0.01)) < 1e-4, String(m.toRelH));
});

test("the east edge works, a hair past it is outside, a float32-sized overshoot is tolerated", () => {
  assert.equal(measure(tilted(), { x: 0, y: 0 }, { x: 10, y: 5 }, 0.15).status, "ok");
  assert.equal(measure(tilted(), { x: 0, y: 0 }, { x: 10.001, y: 5 }, 0.15).status, "unknown");
  assert.equal(measure(tilted(), { x: 0, y: 0 }, { x: 10 + 1e-7, y: 5 }, 0.15).status, "ok");
});

test("a point beside a no-data cell is unknown; the node itself next to it is fine", () => {
  const hole = 25 * 51 + 25; // east 5.0, north 5.0
  const t = tilted({ [hole]: 0 });
  assert.equal(measure(t, { x: 0, y: 0 }, { x: 5.1, y: 5.1 }, 0.15).status, "unknown");
  assert.equal(measure(t, { x: 0, y: 0 }, { x: 6, y: 6 }, 0.15).status, "ok");
});

test("a point on an inferred cell makes the whole measurement inferred", () => {
  const m = measure(tilted({ [10 * 51 + 10]: 2 }), { x: 0, y: 0 }, { x: 2.0, y: 8.0 }, 0.15);
  assert.ok(m.status === "ok" && m.basis === "inferred");
});

test("two points 0.1 m apart on ground with 0.15 m sigma are unknown, not 100 %", () => {
  const m = measure(planeTerrain(), { x: 1, y: 1 }, { x: 1, y: 1.1 }, 0.15);
  assert.equal(m.status, "unknown");
});

test("a non-positive sigma is refused", () => {
  assert.equal(measure(planeTerrain(), { x: 0, y: 0 }, { x: 0, y: 10 }, -0.15).status, "unknown");
  assert.equal(measure(planeTerrain(), { x: 0, y: 0 }, { x: 0, y: 10 }, 0).status, "unknown");
});

test("per-end sigma: an inferred end carries its own, and the combined sigma is their root sum of squares", () => {
  const t = planeTerrain();
  t.status[0] = 2; // the cell under (0, 10) is interpolated
  const m = measure(t, { x: 0, y: 0 }, { x: 0, y: 10 }, basis => (basis === "inferred" ? 0.5 : 0.15));
  assert.equal(m.status, "ok");
  if (m.status !== "ok") return;
  assert.equal(m.fromBasis, "measured");
  assert.equal(m.toBasis, "inferred");
  assert.equal(m.basis, "inferred");
  assert.equal(m.sigmaFromM, 0.15);
  assert.equal(m.sigmaToM, 0.5);
  assert.equal(m.sigmaDeltaHM, Math.sqrt(0.15 ** 2 + 0.5 ** 2));
});

test("a basis with no recorded sigma is unknown and says which basis", () => {
  const t = planeTerrain();
  t.status[0] = 2;
  const m = measure(t, { x: 0, y: 0 }, { x: 0, y: 10 }, basis => (basis === "inferred" ? null : 0.15));
  assert.equal(m.status, "unknown");
  if (m.status === "unknown") assert.match(m.reason, /for inferred cells/);
});
