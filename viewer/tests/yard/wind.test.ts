// Run with: node --test tests/yard/wind.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { windAt, WIND_DEFAULT } from "../../src/yard/render/wind.ts";

const near = (a: number, b: number): void => assert.ok(Math.abs(a - b) < 1e-9, `${a} vs ${b}`);

test("zero strength is no wind", () => {
  assert.deepEqual(windAt(3, 4, 12345, { ...WIND_DEFAULT, strength: 0 }), [0, 0]);
});

test("exact values: unit strength, direction +x, two sines", () => {
  const p = { strength: 1, dirX: 1, dirZ: 0, k1: 0.5, w1: 0.002, k2: 1.3, w2: 0.0031, a1: 0.7, a2: 0.3 };
  // s = a1 sin(k1 (x.d) - w1 t) + a2 sin(k2 (x.d) - w2 t)
  const s = (x: number, t: number): number => 0.7 * Math.sin(0.5 * x - 0.002 * t) + 0.3 * Math.sin(1.3 * x - 0.0031 * t);
  for (const [x, z, t] of [[0, 0, 0], [2, 9, 1000], [-5.5, 1, 40000]] as const) {
    const [dx, dz] = windAt(x, z, t, p);
    near(dx, s(x, t));
    near(dz, 0);
  }
  assert.equal(windAt(0, 0, 0, p)[0], 0);
});

test("the direction is normalised and the field is shared by all callers (a pure function of x, z, t)", () => {
  const p = { ...WIND_DEFAULT, dirX: 3, dirZ: 4 };
  const [dx, dz] = windAt(1, 2, 500, p);
  near(dx / dz, 3 / 4);
  assert.deepEqual(windAt(1, 2, 500, p), windAt(1, 2, 500, p));
});
