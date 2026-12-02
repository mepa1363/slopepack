// M2-11: the cut-open diorama section: dig and fill regions between the ground profile and a pad,
// the seeded ink wobble, and the render-only height exaggeration. Exact answers on z = 0.2 * north.
import test from "node:test";
import assert from "node:assert/strict";
import { buildGroundMirror, pickDown } from "../../src/yard/interact/raycast.ts";
import { cutSection, polygonArea, wobbleOffsets, exaggerate } from "../../src/yard/scene/section.ts";
import { planeTerrain } from "./terrain.test.ts";

/** Ground profile along north at east = 2, from north 2 to 8 (the pad's 6 m side), z = 0.2 * north. */
const profile = (): [number, number][] => Array.from({ length: 61 }, (_, i) => [2 + i * 0.1, Math.round(0.2 * (2 + i * 0.1) * 1e9) / 1e9]);

test("a pad at the mean height cuts equal dig and fill areas (±1 %)", () => {
  const { dig, fill } = cutSection(profile(), 1.0); // mean of z over north 2..8 is 0.2 * 5 = 1.0
  const a = dig.reduce((s, p) => s + polygonArea(p), 0), b = fill.reduce((s, p) => s + polygonArea(p), 0);
  assert.ok(Math.abs(a - b) / a < 0.01, `${a} vs ${b}`);
  assert.ok(Math.abs(a - 0.5 * 3 * 0.6) < 1e-6, String(a)); // a triangle: base 3 m, rise 0.6 m
});

test("a pad below the ground everywhere is all dig; above it all fill; each has one region", () => {
  const low = cutSection(profile(), -1);
  assert.equal(low.fill.length, 0);
  assert.equal(low.dig.length, 1);
  const high = cutSection(profile(), 5);
  assert.equal(high.dig.length, 0);
  assert.equal(high.fill.length, 1);
});

test("polygonArea is exact for a rectangle and independent of winding", () => {
  const sq: [number, number][] = [[0, 0], [2, 0], [2, 3], [0, 3]];
  assert.equal(polygonArea(sq), 6);
  assert.equal(polygonArea([...sq].reverse()), 6);
});

test("the ink wobble is seeded: same seed, same offsets; a different seed differs; small", () => {
  assert.deepEqual(wobbleOffsets(7, 50, 0.02), wobbleOffsets(7, 50, 0.02));
  assert.notEqual(JSON.stringify(wobbleOffsets(7, 50, 0.02)), JSON.stringify(wobbleOffsets(8, 50, 0.02)));
  assert.ok(wobbleOffsets(7, 500, 0.02).every(v => Math.abs(v) <= 0.02));
});

test("exaggeration scales heights for drawing only: 1.5x at (3, 7) draws 2.1 but the raycast stays 1.400", () => {
  const terrain = planeTerrain();
  const hit = pickDown(buildGroundMirror(terrain), 3.0, 7.0)!;
  assert.ok(Math.abs(hit.h - 1.4) <= 0.001);
  const drawn = exaggerate(hit.h, 1.5, 0);
  assert.ok(Math.abs(drawn - 2.1) < 1e-3);
  assert.equal(exaggerate(hit.h, 1, 0), hit.h); // at 1x the drawn height is the measured one
  assert.throws(() => exaggerate(1, 3, 0), /1, 1.5 or 2/);
});
