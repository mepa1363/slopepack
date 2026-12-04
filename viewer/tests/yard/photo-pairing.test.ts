import assert from "node:assert/strict";
import test from "node:test";
import { canSolve, initialPairs, modelPoint, photoPixel, poseBody, reducePairs, MIN_PAIRS } from "../../src/yard/hud/photo-pairing.ts";
import { solvePose } from "../../src/yard/app/surfaces/light/photo-client.ts";
import type { LightApi } from "../../src/yard/app/surfaces/light/env.ts";

const rect = { left: 50, top: 30, width: 400, height: 300 };
const photo = { width_px: 4032, height_px: 3024 };

test("a click on the shown photo becomes a photo pixel; a click outside is nothing", () => {
  assert.deepEqual(photoPixel({ clientX: 150, clientY: 80 }, rect, photo), { u: 1008, v: 504 });
  assert.equal(photoPixel({ clientX: 40, clientY: 80 }, rect, photo), null);
  assert.equal(photoPixel({ clientX: 150, clientY: 331 }, rect, photo), null);
});

test("a ground pick becomes a projected point with the pack origin height added", () => {
  assert.deepEqual(modelPoint({ east: 700010.5, north: 5660020.25, h: 1.5 }, 1045), [700010.5, 5660020.25, 1046.5]);
});

test("pairs need a photo point first, then a model point; undo takes back the last step", () => {
  let s = initialPairs;
  assert.equal(reducePairs(s, { type: "model", point: [1, 2, 3] }), s); // nothing pending: unchanged
  s = reducePairs(s, { type: "photo", u: 10, v: 20 });
  assert.deepEqual(s.pending, { u: 10, v: 20 });
  s = reducePairs(s, { type: "photo", u: 11, v: 21 }); // a second photo click moves the pending point
  assert.deepEqual(s.pending, { u: 11, v: 21 });
  s = reducePairs(s, { type: "model", point: [1, 2, 3] });
  assert.deepEqual(s, { pending: null, pairs: [{ u: 11, v: 21, point: [1, 2, 3] }] });
  assert.deepEqual(reducePairs(s, { type: "undo" }), initialPairs);
  const p = reducePairs(s, { type: "photo", u: 1, v: 1 });
  assert.deepEqual(reducePairs(p, { type: "undo" }), s); // undo drops the pending point first
});

test("five pairs are enough to ask; four are not; the body is exact", () => {
  let s = initialPairs;
  for (let i = 0; i < MIN_PAIRS; i++) {
    assert.equal(canSolve(s), false);
    s = reducePairs(reducePairs(s, { type: "photo", u: i, v: i + 1 }), { type: "model", point: [i, i, 0] });
  }
  assert.equal(canSolve(s), true);
  assert.equal(poseBody("B", s.pairs.slice(0, 1)), '{"option":"B","pairs":[{"u":0,"v":1,"point":[0,0,0]}]}');
});

test("solvePose posts the body to the photo's pose route and returns the engine's answer", async () => {
  const calls: { path: string; body: string }[] = [];
  const api: LightApi = {
    projectId: "p",
    get: async () => new Response("{}"),
    post: async (path, body) => { calls.push({ path, body: String(body) }); return new Response(JSON.stringify({ status: "unknown", reason: "r", label: "illustrative", lines: [] })); },
  };
  const r = await solvePose(api, "abc", '{"x":1}');
  assert.deepEqual(calls, [{ path: "photos/abc/pose", body: '{"x":1}' }]);
  assert.equal(r.status, "unknown");
});
