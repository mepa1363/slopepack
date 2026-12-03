// M2-06: the CPU reference for the selection outline: a mask dilated by exactly r px (disc kernel).
import test from "node:test";
import assert from "node:assert/strict";
import { dilateMask, outlineRing } from "../../src/yard/render/dilate.ts";

const mask = (w: number, h: number, on: [number, number][]): Uint8Array => {
  const m = new Uint8Array(w * h);
  for (const [x, y] of on) m[y * w + x] = 1;
  return m;
};

test("one pixel dilated by 2 is a disc of 13 pixels (|d|² ≤ 4)", () => {
  const d = dilateMask(mask(9, 9, [[4, 4]]), 9, 9, 2);
  assert.equal(d.reduce((a, b) => a + b, 0), 13);
  assert.equal(d[4 * 9 + 6], 1); // 2 px east
  assert.equal(d[4 * 9 + 7], 0); // 3 px east
  assert.equal(d[6 * 9 + 6], 0); // (2,2) is 2.83 px away
});

test("a 3x3 block dilated by 2 reaches exactly 2 px from its edge on the axes", () => {
  const on: [number, number][] = [];
  for (let y = 4; y <= 6; y++) for (let x = 4; x <= 6; x++) on.push([x, y]);
  const d = dilateMask(mask(11, 11, on), 11, 11, 2);
  assert.equal(d[5 * 11 + 8], 1); // 2 px right of the block's right edge (x = 6)
  assert.equal(d[5 * 11 + 9], 0);
  assert.equal(d[2 * 11 + 5], 1);
  assert.equal(d[1 * 11 + 5], 0);
});

test("the ring is the dilation minus the object itself, and never covers the object", () => {
  const m = mask(9, 9, [[4, 4]]);
  const ring = outlineRing(m, 9, 9, 2);
  assert.equal(ring.reduce((a, b) => a + b, 0), 12);
  assert.equal(ring[4 * 9 + 4], 0);
});

test("dilation stops at the image edge without wrapping", () => {
  const d = dilateMask(mask(5, 5, [[0, 0]]), 5, 5, 2);
  assert.equal(d[0 * 5 + 4], 0);
  assert.equal(d[4 * 5 + 0], 0);
  assert.equal(d[0 * 5 + 2], 1);
});
