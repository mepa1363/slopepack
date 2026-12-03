import test from "node:test";
import assert from "node:assert/strict";
import { fittedScanLabel, scanPositions } from "../../src/yard/scene/scan.ts";

test("pack-local [x, y, z] (east, north, up) becomes three.js [x, z, -y]", () => {
  const out = scanPositions([[1, 2, 3], [-4, 5.5, 0.25]]);
  assert.ok(out instanceof Float32Array);
  assert.deepEqual(Array.from(out), [1, 3, -2, -4, 0.25, -5.5]);
});

test("an empty scan gives an empty buffer", () => {
  assert.equal(scanPositions([]).length, 0);
});

test("the label carries sigma and says accuracy is unverified", () => {
  assert.equal(
    fittedScanLabel({ sigma_v_m: 0.153, sigma_h_m: 0.2, independent_accuracy_status: "unknown" }),
    "Fitted scan, ±0.15 m vertical, ±0.20 m horizontal, accuracy unverified",
  );
  assert.equal(
    fittedScanLabel({ sigma_v_m: 0.05, sigma_h_m: null, independent_accuracy_status: "pass" }),
    "Fitted scan, ±0.05 m vertical, horizontal unknown, checked against survey",
  );
});
