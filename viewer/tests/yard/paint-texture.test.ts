// Run with: node --test tests/yard/paint-texture.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { paintStroke } from "../../src/yard/doc/paint.ts";
import { paintWindow, triplanarWeights, useTriplanar, TRIPLANAR_ABOVE_PCT } from "../../src/yard/render/paint-texture.ts";

test("a 1.0 m disk is a 20 x 20 window holding 316 painted texels, each class index + 1", () => {
  const paint = paintStroke(null, [[10, 10]], 1.0, "mulch")!;
  const win = paintWindow(paint, 0, 0, 1024)!;
  assert.equal(win.w, 20);
  assert.equal(win.h, 20);
  assert.equal(win.data.length, 400);
  let painted = 0;
  for (const v of win.data) {
    if (v !== 0) { assert.equal(v, 2); painted++; } // mulch is class index 1
  }
  assert.equal(painted, 316);
  assert.ok(Math.abs(win.localX0 - 9.0) < 1e-9 && Math.abs(win.localY0 - 9.0) < 1e-9);
});

test("the window origin is computed in doubles: a pack origin off the 0.10 m lattice shifts it by the exact offset", () => {
  const paint = { raster_sha256: "x", classes: ["lawn"], cell_m: 0.1, runs: [[56_500_000, 5_000_000, 3, 0]] } as never;
  const win = paintWindow(paint, 500_000.03, 5_650_000, 1024)!;
  assert.ok(Math.abs(win.localX0 - -0.03) < 1e-6, String(win.localX0));
  assert.ok(Math.abs(win.localY0 - 0) < 1e-6, String(win.localY0));
  assert.equal(win.w, 3);
  assert.equal(win.h, 1);
  assert.deepEqual([...win.data], [1, 1, 1]);
});

test("no paint, no window; a window wider than the device can hold is refused, never cropped", () => {
  assert.equal(paintWindow(null, 0, 0, 1024), null);
  const paint = paintStroke(null, [[10, 10]], 1.0, "lawn")!;
  assert.throws(() => paintWindow(paint, 0, 0, 19), /too large/);
  assert.ok(paintWindow(paint, 0, 0, 20));
});

test("triplanar sampling starts above 20 % slope, not at it", () => {
  assert.equal(TRIPLANAR_ABOVE_PCT, 20);
  assert.equal(useTriplanar(20), false);
  assert.equal(useTriplanar(20.01), true);
  assert.equal(useTriplanar(0), false);
});

test("triplanar weights are |n| over the sum of |n|", () => {
  const w = triplanarWeights([0.6, 0.8, 0]);
  assert.ok(Math.abs(w[0] - 3 / 7) < 1e-12 && Math.abs(w[1] - 4 / 7) < 1e-12 && w[2] === 0);
  const flat = triplanarWeights([0, 1, 0]);
  assert.deepEqual(flat, [0, 1, 0]);
  assert.deepEqual(triplanarWeights([0, -1, 0]), [0, 1, 0]);
});

test("rows run south to north and columns west to east: an asymmetric two-row window, whole array", () => {
  const paint = { raster_sha256: "x", classes: ["lawn", "gravel"], cell_m: 0.1, runs: [[100, 50, 3, 0], [101, 52, 1, 2]] } as never;
  const win = paintWindow(paint, 0, 0, 1024)!;
  assert.equal(win.w, 3);
  assert.equal(win.h, 2);
  assert.deepEqual([...win.data], [1, 1, 1, 0, 0, 3]); // row 100 (south) first; gravel is class index 2 -> 3
  assert.ok(Math.abs(win.localX0 - 5.0) < 1e-9 && Math.abs(win.localY0 - 10.0) < 1e-9);
});

test("a paint on another cell size is refused", () => {
  const paint = { raster_sha256: "x", classes: ["lawn"], cell_m: 0.2, runs: [[1, 1, 1, 0]] } as never;
  assert.throws(() => paintWindow(paint, 0, 0, 1024), /0\.2 m cell/);
});
