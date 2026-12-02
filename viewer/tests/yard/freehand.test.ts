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
