// Run with: node --test tests/yard/shape-ops.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import {
  brushOp, edgeNames, edgesOp, levelStepOp, padLevel, padOp, rectRing, ringProblem, simplifyStroke, type Pt,
} from "../../src/yard/interact/shape.ts";

const meta = { at: "2026-12-03", opId: "o".repeat(32), option: "A" };

test("padLevel snaps the mean ground to 0.05 m", () => {
  const ring = rectRing([0, 0], [4, 6]);
  assert.equal(padLevel(ring, () => 1000), 1000);
  assert.equal(padLevel(ring, (e) => 1000.5 + 0.0 * e + 0.2301), 1000.75); // 1000.7301 -> 1000.75
  assert.equal(padLevel(ring, () => null), null);
});

test("ringProblem names each way an outline fails", () => {
  assert.match(ringProblem([[0, 0], [1, 0]])!, /three corners/);
  assert.match(ringProblem([[0, 0], [1, 0], [2, 0]])!, /no area/);
  assert.match(ringProblem([[0, 0], [6, 0], [1, 4], [5, 5]])!, /crosses itself/);
  const big: Pt[] = Array.from({ length: 81 }, (_, i) => [Math.cos((i * 2 * Math.PI) / 81) * 50, Math.sin((i * 2 * Math.PI) / 81) * 50]);
  assert.match(ringProblem(big)!, /Simplify the outline/);
  assert.equal(ringProblem(big.slice(0, 80)), null);
  assert.equal(ringProblem(rectRing([0, 0], [4, 6])), null);
});

test("padOp is one add of a terrace with the level labelled default and no edges", () => {
  const op = padOp(rectRing([0, 0], [4, 6]), 1000, "a".repeat(32), meta) as any;
  assert.equal(op.target, "stamp");
  assert.deepEqual(op.geometry_projected.coordinates[0], [[0, 0], [4, 0], [4, 6], [0, 6], [0, 0]]);
  assert.deepEqual(op.values, { level_m: { v: 1000, src: "default" } });
});

test("level step and edge toggle are user updates", () => {
  const stamp = { id: "s", params: { level_m: { value: 1000.0 }, edges: { value: "wwww" } } };
  assert.deepEqual((levelStepOp(stamp, 1, meta) as any).values, { level_m: { v: 1000.05, src: "user" } });
  assert.deepEqual((levelStepOp(stamp, -1, meta) as any).values, { level_m: { v: 999.95, src: "user" } });
  assert.deepEqual((edgesOp(stamp, 2, meta) as any).values, { edges: { v: "wwbw", src: "user" } });
});

test("edge names face the compass side, whichever way the ring runs", () => {
  const ccw = rectRing([0, 0], [4, 6]);
  assert.deepEqual(edgeNames(ccw), ["south", "east", "north", "west"]);
  assert.deepEqual(edgeNames([...ccw].reverse()), ["north", "east", "south", "west"]);
  assert.deepEqual(edgeNames([[0, 0], [2, 0], [4, 0], [4, 6], [0, 6]]), ["south 1", "south 2", "east", "north", "west"]);
});

test("simplifyStroke keeps ends and corners and caps the points", () => {
  assert.deepEqual(simplifyStroke(Array.from({ length: 1000 }, (_, i) => [i * 0.01, 0] as Pt)), [[0, 0], [9.99, 0]]);
  const ell: Pt[] = [...Array.from({ length: 11 }, (_, i) => [i, 0] as Pt), ...Array.from({ length: 10 }, (_, i) => [10, i + 1] as Pt)];
  assert.deepEqual(simplifyStroke(ell), [[0, 0], [10, 0], [10, 10]]);
  const zig = Array.from({ length: 2000 }, (_, i) => [i * 0.05, i % 2 ? 0.5 : -0.5] as Pt);
  const out = simplifyStroke(zig);
  assert.ok(out.length <= 500 && out.length >= 2);
  assert.deepEqual(out[0], zig[0]);
  assert.deepEqual(out[out.length - 1], zig[1999]);
});

test("brushOp labels untouched values default and refuses a point", () => {
  const v = { mode: "raise" as const, radius_m: 1, strength_m: 0.3, touched: { radius: false, strength: true } };
  const op = brushOp([[0, 0], [5, 0]], v, "b".repeat(32), meta) as any;
  assert.equal(op.target, "brush");
  assert.deepEqual(op.values, { mode: { v: "raise", src: "user" }, radius_m: { v: 1, src: "default" }, strength_m: { v: 0.3, src: "user" } });
  assert.throws(() => brushOp([[0, 0]], v, "b".repeat(32), meta), /at least two points/);
});
