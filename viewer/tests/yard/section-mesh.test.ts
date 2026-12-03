// M2-11c: the diorama section's data: which edges face the camera, the topsoil band, the dig and fill
// regions between the existing and the design profile, and the 3D placement. Exact answers on z = 0.2*y.
import test from "node:test";
import assert from "node:assert/strict";
import { cutBetween, polygonArea, facingEdges, sectionProfile, TOPSOIL_M, SLAB_M, toWorldXYZ } from "../../src/yard/scene/section.ts";

const existing = (_x: number, y: number): number => 0.2 * y;
const padded = (x: number, y: number): number => (x >= 3 && x <= 7 && y >= 2 && y <= 8 ? 1.0 : 0.2 * y);

test("facingEdges: the two edges on the camera's side, by bearing from the target", () => {
  assert.deepEqual(facingEdges(45).sort(), ["E", "N"]);   // camera north-east of the target
  assert.deepEqual(facingEdges(135).sort(), ["E", "S"]);
  assert.deepEqual(facingEdges(225).sort(), ["S", "W"]);
  assert.deepEqual(facingEdges(315).sort(), ["N", "W"]);
  assert.deepEqual(facingEdges(-45).sort(), ["N", "W"]);
  assert.deepEqual(facingEdges(405).sort(), ["E", "N"]);
});

test("cutBetween: a 4 x 6 pad at level 1.0 digs and fills 0.9 m2 each (plus equal ramps) along the pad's centre line", () => {
  const p = sectionProfile({ a: [5, 0], b: [5, 10] }, 0.1, existing, padded);
  const { dig, fill } = cutBetween(p.s, p.existing, p.design);
  assert.equal(dig.length, 1);
  assert.equal(fill.length, 1);
  const d = polygonArea(dig[0]), f = polygonArea(fill[0]);
  assert.ok(Math.abs(d - f) / d < 1e-9, `${d} vs ${f}`);
  assert.ok(Math.abs(d - 0.93) < 1e-6, String(d)); // 0.9 triangle + 0.03 for the one-sample ramp
});

test("cutBetween refuses unsorted samples and a missing height (never guessed)", () => {
  assert.throws(() => cutBetween([0, 1, 1], [0, 0, 0], [0, 0, 0]));
  assert.throws(() => cutBetween([0, 1], [0, NaN], [0, 0]));
  assert.throws(() => cutBetween([0, 1], [0, 0], [0]));
});

test("a profile where design equals existing has no dig and no fill", () => {
  const p = sectionProfile({ a: [0, 0], b: [0, 10] }, 0.5, existing, existing);
  const r = cutBetween(p.s, p.existing, p.design);
  assert.deepEqual(r, { dig: [], fill: [] });
});

test("the topsoil band is 0.45 m under the design profile at every sample, the slab 2.2 m below the lowest ground", () => {
  const p = sectionProfile({ a: [5, 0], b: [5, 10] }, 0.1, existing, padded);
  assert.equal(TOPSOIL_M, 0.45);
  assert.equal(SLAB_M, 2.2);
  for (let i = 0; i < p.s.length; i++) assert.ok(Math.abs(p.design[i]! - p.topsoilBase[i]! - 0.45) < 1e-12);
  assert.ok(Math.abs(p.bottom - (Math.min(...p.existing, ...p.design) - 2.2)) < 1e-12);
});

test("sections are placed in three.js axes: x east, up y, z = -north, and the exaggeration factor is not applied", () => {
  assert.deepEqual(toWorldXYZ({ a: [5, 0], b: [5, 10] }, 4, 1.2), [5, 1.2, -4]);
  assert.deepEqual(toWorldXYZ({ a: [0, 3], b: [10, 3] }, 4, 1.2), [4, 1.2, -3]);
});

test("regions touching both ends, crossing between samples: exact areas", () => {
  // existing 0, design = s - 0.55; the samples 0, 0.5, 1 put the crossing at s = 0.55 between two of them.
  const r = cutBetween([0, 0.5, 1], [0, 0, 0], [-0.55, -0.05, 0.45]);
  assert.equal(r.dig.length, 1);
  assert.equal(r.fill.length, 1);
  assert.ok(Math.abs(polygonArea(r.dig[0]) - 0.55 * 0.55 / 2) < 1e-12, String(polygonArea(r.dig[0])));
  assert.ok(Math.abs(polygonArea(r.fill[0]) - 0.45 * 0.45 / 2) < 1e-12, String(polygonArea(r.fill[0])));
});

test("a single-sample region between two level samples is a triangle", () => {
  const r = cutBetween([0, 1, 2], [0, 1, 0], [0, 0, 0]);
  assert.equal(r.fill.length, 0);
  assert.equal(r.dig.length, 1);
  assert.ok(Math.abs(polygonArea(r.dig[0]) - 1) < 1e-12);
});

test("heights within 1 mm are the same ground: no slivers", () => {
  const r = cutBetween([0, 1, 2], [1, 1, 1], [1.0004, 0.9996, 1]);
  assert.deepEqual(r, { dig: [], fill: [] });
});

test("a missing height refuses in sectionProfile too, with or without dig and fill", () => {
  assert.throws(() => sectionProfile({ a: [0, 0], b: [0, 10] }, 1, () => NaN, existing), /no height/);
  assert.throws(() => sectionProfile({ a: [0, 0], b: [0, 10] }, 1, existing, (_x, y) => (y > 5 ? NaN : 0)), /no height/);
});

test("one slab bottom for both faces when the caller passes it", () => {
  const p = sectionProfile({ a: [5, 0], b: [5, 10] }, 1, existing, existing, -3);
  assert.equal(p.bottom, -3);
});
