// M8-02: splat centres are made relative to the pack origin in float64, and only then rounded to float32.
import test from "node:test";
import assert from "node:assert/strict";
import { localCentres, zUp } from "../../src/yard/reality/frame.ts";

test("a centre 200 m from the origin keeps better than 1 mm in float32", () => {
  const out = localCentres([[200, 200, 30]], { x: 0, y: 0, z: 0, heading_deg: 0 });
  assert.ok(Math.abs(out[0] - 200) <= 1e-3 && Math.abs(out[1] - 200) <= 1e-3 && Math.abs(out[2] - 30) <= 1e-3);
});

test("an absolute northing in float32 loses more than 0.1 m, which is why centres are origin-relative", () => {
  assert.ok(Math.abs(Math.fround(5659000.1234) - 5659000.1234) > 0.1);
});

test("heading is a right-handed turn about vertical, then the translation", () => {
  const out = localCentres([[1, 0, 0]], { x: 10, y: 20, z: 30, heading_deg: 90 });
  assert.ok(Math.abs(out[0] - 10) < 1e-6 && Math.abs(out[1] - 21) < 1e-6 && Math.abs(out[2] - 30) < 1e-6);
});

test("ARKit Y-up becomes right-handed X, -Z, Y (same as scan_fit.metric_z_up)", () => {
  assert.deepEqual(zUp([[1, 2, 3]], "Y"), [[1, -3, 2]]);
  assert.deepEqual(zUp([[1, 2, 3]], "Z"), [[1, 2, 3]]);
});
