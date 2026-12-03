import test from "node:test";
import assert from "node:assert/strict";
import { scanPositions } from "../../src/yard/scene/scan.ts";

test("pack-local [x, y, z] (east, north, up) becomes three.js [x, z, -y]", () => {
  const out = scanPositions([[1, 2, 3], [-4, 5.5, 0.25]]);
  assert.ok(out instanceof Float32Array);
  assert.deepEqual(Array.from(out), [1, 3, -2, -4, 0.25, -5.5]);
});

test("an empty scan gives an empty buffer", () => {
  assert.equal(scanPositions([]).length, 0);
});
