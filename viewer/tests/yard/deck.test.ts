// Run with: node --test tests/yard/deck.test.ts. The P2 deck, ported (M4-03).
import test from "node:test";
import assert from "node:assert/strict";
import { deckLayout, DECK_POST_SPACING_M } from "../../src/yard/scene/builders/deck.ts";
import type { Point } from "../../src/pack.ts";

const ground = (_x: number, y: number): number => 0.2 * y;
// 4 x 3 m, long side along x (heading 90), open ring in local metres.
const ring: Point[] = [[0, 0], [4, 0], [4, 3], [0, 3]];
const input = { ring, headingDeg: 90, topAboveGround: 0.3, rail: false, railHeight: 0.9 };

test("top level is read at the uphill edge: ground 0.6 + 0.3 = 0.900", () => {
  const l = deckLayout(input, ground);
  assert.ok(Math.abs(l.floor - 0.9) < 1e-9);
  assert.deepEqual(l.referenceEdge, [[4, 3], [0, 3]]);
});

test("far-end clearance is 0.900 at y = 0", () => {
  const l = deckLayout(input, ground);
  assert.ok(Math.abs(l.clearanceFarEnd! - 0.9) < 1e-9);
});

test("posts: 3 spans of 4/3 m <= 1.8 m, 4 per long edge, exactly 8", () => {
  const l = deckLayout(input, ground);
  assert.equal(DECK_POST_SPACING_M, 1.8);
  assert.equal(l.posts.length, 8);
  const xs = [0, 4 / 3, 8 / 3, 4];
  for (const y of [0, 3]) {
    const row = l.posts.filter(p => p.y === y).map(p => p.x).sort((a, b) => a - b);
    assert.equal(row.length, 4);
    row.forEach((x, i) => assert.ok(Math.abs(x - xs[i]) < 1e-9));
  }
  for (const p of l.posts) assert.ok(Math.abs(p.base! - 0.2 * p.y) < 1e-9);
});

test("the engine's floor level wins when it is known", () => {
  assert.equal(deckLayout({ ...input, floorLevel: 3.25 }, ground).floor, 3.25);
});

test("rail adds a top at floor + rail height", () => {
  const l = deckLayout({ ...input, rail: true }, ground);
  assert.ok(Math.abs(l.railTop! - 1.8) < 1e-9);
  assert.equal(deckLayout(input, ground).railTop, null);
});

test("a NaN ground height at one edge does not hide the others", () => {
  const g = (_x: number, y: number): number => (y === 0 ? NaN : 0.2 * y);
  const l = deckLayout(input, (x, y) => (y === 0 && x === 2 ? NaN : g(x, y)));
  assert.ok(Math.abs(l.floor - 0.9) < 1e-9);
  assert.equal(l.clearanceFarEnd, null);
});

test("with no known ground and no engine floor the deck level is refused, not guessed", () => {
  assert.throws(() => deckLayout(input, () => NaN), /not known/);
});

test("posts follow the long sides even when width > length", () => {
  const tall: Point[] = [[0, 0], [3, 0], [3, 4], [0, 4]];
  const l = deckLayout({ ...input, ring: tall, headingDeg: 0 }, ground);
  assert.equal(l.posts.length, 8);
  assert.ok(l.posts.every(p => p.x === 0 || p.x === 3));
});
