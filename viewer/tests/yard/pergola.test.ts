// Run with: node --test tests/yard/pergola.test.ts. Pergola posts (M4-04).
import test from "node:test";
import assert from "node:assert/strict";
import { pergolaLayout, buildPergola } from "../../src/yard/scene/builders/pergola.ts";
import type { Point } from "../../src/pack.ts";

const ground = (_x: number, y: number): number => 0.2 * y;
// 4 x 3 m, long side north, centre (10, 10). The studio rectangle at heading 0.
const ring: Point[] = [[8.5, 8], [8.5, 12], [11.5, 12], [11.5, 8]];
const input = { ring, headingDeg: 0, height: 2.4, postSpacing: 2 };

test("six posts on the long sides and a level roof at the centre ground plus height", () => {
  const layout = pergolaLayout(input, ground);
  assert.equal(layout.posts.length, 6);
  const ys = layout.posts.map((p) => p.y).sort((a, b) => a - b);
  assert.deepEqual(ys, [8, 8, 10, 10, 12, 12]);
  assert.equal(layout.posts.filter((p) => p.x === 8.5).length, 3);
  assert.equal(layout.posts.filter((p) => p.x === 11.5).length, 3);
  assert.ok(Math.abs(layout.top! - 4.4) < 1e-9);
  assert.equal(layout.beams.length, 2);
  assert.equal(layout.rafters.length, 9);

  const built = buildPergola(input, layout);
  const post = built.posts.find((p) => Math.abs(p.at.x - 8.5) < 1e-9 && Math.abs(p.at.z - (-8)) < 1e-9)!;
  // ground 1.6, roof 4.4, the post is centred between them
  assert.ok(Math.abs(post.at.y - 3) < 1e-9);
  assert.ok(Math.abs(post.scale.y - 2.8) < 1e-9);
});

test("no ground at the centre leaves the roof unset", () => {
  const layout = pergolaLayout(input, () => NaN);
  assert.equal(layout.top, null);
  assert.equal(buildPergola(input, layout).posts.length, 0);
});
