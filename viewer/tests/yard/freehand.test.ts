import assert from "node:assert/strict";
import test from "node:test";
import type { Point } from "../../src/pack.ts";
import { addSample, MAX_SAMPLES, MIN_HITS, MIN_SAMPLE_STEP_M, previewPoints, strokeVerdict } from "../../src/yard/interact/freehand.ts";

test("a sample closer than the step to the last kept one is skipped", () => {
  const points: Point[] = [];
  assert.equal(addSample(points, [0, 0]), true);
  assert.equal(addSample(points, [MIN_SAMPLE_STEP_M / 2, 0]), false);
  assert.equal(addSample(points, [MIN_SAMPLE_STEP_M, 0]), true);
  assert.deepEqual(points, [[0, 0], [MIN_SAMPLE_STEP_M, 0]]);
});

test("a stroke is capped at the server's limit", () => {
  const points: Point[] = [];
  for (let i = 0; i < MAX_SAMPLES + 50; i++) addSample(points, [i, 0]);
  assert.equal(points.length, MAX_SAMPLES);
});

test("fewer than three ground hits is refused in words, and a miss is not guessed", () => {
  assert.equal(strokeVerdict(MIN_HITS, 0), null);
  assert.equal(strokeVerdict(10, 4), null);
  assert.match(strokeVerdict(2, 5)!, /Only 2 points of .*\(5 missed it\)/);
  assert.match(strokeVerdict(1, 1)!, /Only 1 point of/);
  assert.match(strokeVerdict(0, 0)!, /too short/);
});

test("a polygon's preview points drop the repeated end point; a line keeps its points", () => {
  const ring: Point[] = [[0, 0], [4, 0], [4, 3], [0, 3], [0, 0]];
  assert.equal(previewPoints({ type: "Polygon", coordinates: [ring] }).length, 4);
  assert.deepEqual(previewPoints({ type: "LineString", coordinates: [[0, 0], [1, 1]] }), [[0, 0], [1, 1]]);
});

import { createInk } from "../../src/yard/interact/freehand.ts";

type Ev = { isPrimary: boolean; at: Point | null };
const ev = (x: number | null, primary = true): Ev => ({ isPrimary: primary, at: x === null ? null : [x, 0] });
const pick = (e: Ev): Point | null => e.at;

test("ink: a press then ten moves 0.03 m apart keeps a point every 0.06 m", () => {
  const ink = createInk(pick);
  assert.equal(ink.down(ev(0)), true);
  for (let k = 1; k <= 10; k++) ink.move(ev(0.03 * k));
  assert.deepEqual(ink.points.map(p => Math.round(p[0] * 100)), [0, 6, 12, 18, 24, 30]);
  const done = ink.up(ev(0.3))!;
  assert.equal(done.points.length, 6);
  assert.equal(done.misses, 0);
  assert.equal(ink.active, false);
});

test("ink: a sample whose ray misses the ground is counted, not guessed", () => {
  const ink = createInk(pick);
  ink.down(ev(0));
  ink.move(ev(null));
  ink.move(ev(null));
  ink.move(ev(1));
  const done = ink.up(ev(null))!;
  assert.equal(done.misses, 3);
  assert.deepEqual(done.points, [[0, 0], [1, 0]]);
});

test("ink: a second finger neither starts nor extends a stroke", () => {
  const ink = createInk(pick);
  assert.equal(ink.down(ev(0, false)), false);
  assert.equal(ink.active, false);
  ink.down(ev(0));
  assert.equal(ink.down(ev(5)), false); // already drawing: the press does not restart it
  ink.move(ev(1, false));
  assert.equal(ink.points.length, 1);
});

test("ink: cancel gives no stroke, and a move or release with no stroke does nothing", () => {
  const ink = createInk(pick);
  ink.down(ev(0));
  ink.cancel();
  assert.equal(ink.active, false);
  assert.equal(ink.up(ev(1)), null);
  ink.move(ev(2));
  assert.deepEqual(ink.points, []);
});

test("ink: a second finger lifting does not end the stroke", () => {
  const ink = createInk(pick);
  ink.down(ev(0));
  assert.equal(ink.up(ev(3, false)), null);
  assert.equal(ink.active, true);
  assert.equal(ink.up(ev(1))!.points.length, 2);
});
