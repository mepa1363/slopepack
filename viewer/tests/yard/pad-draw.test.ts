// Run with: node --test tests/yard/pad-draw.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { createPadDraw } from "../../src/yard/interact/pad-draw.ts";

test("a drag from (0,0) to (4,6) is the counter-clockwise rectangle", () => {
  const d = createPadDraw();
  d.down([100, 100], [0, 0]);
  d.move([120, 130], [4, 6]);
  assert.equal(d.dragging, true);
  assert.deepEqual(d.up([120, 130], [4, 6]), [[0, 0], [4, 0], [4, 6], [0, 6]]);
});

test("clicks (0,0),(4,0),(4,6) then a click near the first corner close a 3-corner ring", () => {
  const d = createPadDraw();
  const click = (g: [number, number]) => { d.down([0, 0], g); return d.up([0, 0], g); };
  assert.equal(click([0, 0]), null);
  assert.equal(click([4, 0]), null);
  assert.equal(click([4, 6]), null);
  assert.deepEqual(click([0.1, 0.1]), [[0, 0], [4, 0], [4, 6]]);
});

test("Enter closes three clicked corners and gives null after two", () => {
  const d = createPadDraw();
  const click = (g: [number, number]) => { d.down([0, 0], g); d.up([0, 0], g); };
  click([0, 0]); click([4, 0]);
  assert.equal(d.finish(), null);
  click([4, 6]);
  assert.deepEqual(d.finish(), [[0, 0], [4, 0], [4, 6]]);
});

test("cancel forgets the corners; a flat drag makes no pad", () => {
  const d = createPadDraw();
  d.down([0, 0], [0, 0]); d.up([0, 0], [0, 0]);
  d.cancel();
  assert.deepEqual(d.corners, []);
  d.down([0, 0], [0, 0]); d.move([50, 0], [5, 0]);
  assert.equal(d.up([50, 0], [5, 0]), null);
});
