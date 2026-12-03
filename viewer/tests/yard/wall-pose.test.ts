// Run with: node --test tests/yard/wall-pose.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { wallPose } from "../../src/yard/render/wall-pose.ts";

test("a wall running north is turned a quarter turn and 5 m long, centred on the line", () => {
  const p = wallPose([0, 0], [0, 5], 1000);
  assert.ok(Math.abs(p.rotationY - Math.PI / 2) < 1e-12);
  assert.equal(p.length, 5);
  assert.deepEqual(p.position, [0, 1000, -2.5]);
});

test("a wall running east is not turned and 3 m long", () => {
  const p = wallPose([1, 1], [4, 1], 0);
  assert.equal(p.rotationY, 0);
  assert.equal(p.length, 3);
  assert.deepEqual(p.position, [2.5, 0, -1]);
});
