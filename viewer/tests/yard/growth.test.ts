// Run with: node --test tests/yard/growth.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { growthScale } from "../../src/yard/catalog/growth.ts";
import { SPECIES } from "../../src/yard/catalog/species.ts";

test("scale is 1 at years_to_mature, sapling_fraction at 0, and the smooth-step midpoint between", () => {
  assert.equal(growthScale(10, 10, 0.2), 1);
  assert.equal(growthScale(0, 10, 0.2), 0.2);
  assert.ok(Math.abs(growthScale(5, 10, 0.2) - 0.6) < 1e-12);
});

test("scale stays at 1 past maturity and at the sapling size before planting", () => {
  assert.equal(growthScale(40, 10, 0.2), 1);
  assert.equal(growthScale(-3, 10, 0.2), 0.2);
});

test("every species is exactly 1 at maturity, its sapling fraction at 0, and monotone over 0-30 years", () => {
  for (const s of SPECIES) {
    assert.equal(growthScale(s.years_to_mature, s.years_to_mature, s.sapling_fraction), 1, s.id);
    assert.equal(growthScale(0, s.years_to_mature, s.sapling_fraction), s.sapling_fraction, s.id);
    let prev = -Infinity;
    for (let age = 0; age <= 30; age += 0.25) {
      const v = growthScale(age, s.years_to_mature, s.sapling_fraction);
      assert.ok(v >= prev, `${s.id} not monotone at ${age}`);
      prev = v;
    }
  }
});

test("bad inputs never give NaN: no growth period is mature, a non-finite age is the sapling", () => {
  assert.equal(growthScale(3, 0, 0.2), 1);
  assert.equal(growthScale(NaN, 10, 0.2), 0.2);
});
