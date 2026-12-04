// Per-axis triplanar normal blend. Expected values are worked by hand from the swizzle, not copied
// out of a previous run of the function.
import test from "node:test";
import assert from "node:assert/strict";
import { triplanarAxisNormal, type Vec3 } from "../../src/yard/render/materials/triplanar-normal.ts";

const flat: Vec3 = [0, 0, 1];
const near = (got: Vec3, want: Vec3) => {
  for (let i = 0; i < 3; i++) assert.ok(Math.abs(got[i] - want[i]) < 1e-9, `${got} vs ${want}`);
};

test("a flat sample on an upward face stays the geometric normal", () => {
  near(triplanarAxisNormal([0, 1, 0], flat, flat, flat), [0, 1, 0]);
});

test("a Y-axis sample tilts in the XZ plane, and a downward face flips", () => {
  // Y plane UV is (z, x): tangent +Z, bitangent +X, axis +Y. Sample (0.6, 0, 0.8) -> (0, 0.8, 0.6).
  near(triplanarAxisNormal([0, 1, 0], flat, [0.6, 0, 0.8], flat), [0, 0.8, 0.6]);
  near(triplanarAxisNormal([0, -1, 0], flat, flat, flat), [0, -1, 0]);
});

test("an X-axis sample tilts in the YZ plane", () => {
  // X plane UV is (y, z): tangent +Y, bitangent +Z, axis +X. Sample (0.6, 0, 0.8) -> (0.8, 0.6, 0).
  near(triplanarAxisNormal([1, 0, 0], [0.6, 0, 0.8], flat, flat), [0.8, 0.6, 0]);
});
