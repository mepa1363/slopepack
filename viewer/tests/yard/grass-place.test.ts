// Run with: node --test tests/yard/grass-place.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { placeBlades, bladeReach, BLADE } from "../../src/yard/render/grass-place.ts";
import { TIERS, grassRadiusM } from "../../src/yard/render/tiers.ts";
import { WIND_DEFAULT } from "../../src/yard/render/wind.ts";

const OE = 500_000, ON = 5_650_000; // both on the 0.10 m lattice
const CI = Math.round(OE / 0.1), CJ = Math.round(ON / 0.1);
const flat = (): number => 1.5;
const base = { centreE: OE, centreN: ON, originE: OE, originN: ON, groundAt: flat };

// Half the disk is lawn: every cell east of the centre line (i >= CI). The disk is symmetric about
// a lattice vertex, so the lawn fraction is exactly 1/2.
const east = (i: number): boolean => i >= CI;

test("tier caps x lawn fraction: medium r = 8 m, low r = 8 m, high r = 15 m", () => {
  for (const [tier, phone, expected] of [["medium", true, 25_000], ["low", true, 5_000], ["high", false, 150_000]] as const) {
    const r = grassRadiusM(phone);
    const set = placeBlades({ ...base, lawnAt: (i) => east(i), radiusM: r, cap: TIERS[tier].grassBlades });
    assert.equal(set.count, expected, tier);
    assert.ok(Math.abs(set.count - TIERS[tier].grassBlades * 0.5) <= 0.01 * TIERS[tier].grassBlades * 0.5);
    assert.equal(set.dropped, 0);
  }
});

test("the disk has the exact cell count: (2 di + 1)^2 + (2 dj + 1)^2 <= (2 r / 0.1)^2", () => {
  assert.equal(placeBlades({ ...base, lawnAt: () => true, radiusM: 8, cap: 50_000 }).diskCells, 20_108);
  assert.equal(placeBlades({ ...base, lawnAt: () => true, radiusM: 15, cap: 50_000 }).diskCells, 70_688);
  assert.equal(placeBlades({ ...base, lawnAt: (i) => east(i), radiusM: 8, cap: 50_000 }).lawnCells, 10_054);
});

test("an all-lawn disk gets exactly the cap; no lawn gets none", () => {
  assert.equal(placeBlades({ ...base, lawnAt: () => true, radiusM: 8, cap: 50_000 }).count, 50_000);
  assert.equal(placeBlades({ ...base, lawnAt: () => false, radiusM: 8, cap: 50_000 }).count, 0);
});

test("every blade stands in a lawn cell, inside the disk, with its jitter inside the cell", () => {
  const lawn = (i: number, j: number): boolean => east(i) && !(i >= CI + 20 && i < CI + 30 && j >= CJ && j < CJ + 10); // a 1 m hole
  const set = placeBlades({ ...base, lawnAt: lawn, radiusM: 8, cap: 50_000 });
  assert.ok(set.count > 0);
  for (let b = 0; b < set.count; b++) {
    const e = set.base[b * 3] + OE, n = -set.base[b * 3 + 2] + ON;
    const i = Math.floor(e / 0.1 + 1e-9), j = Math.floor(n / 0.1 + 1e-9);
    assert.ok(lawn(i, j), `blade ${b} in non-lawn cell ${i},${j}`);
    const fx = e / 0.1 - i, fy = n / 0.1 - j;
    assert.ok(fx >= 0.05 - 1e-6 && fx < 0.95 + 1e-6 && fy >= 0.05 - 1e-6 && fy < 0.95 + 1e-6, `${fx} ${fy}`);
    assert.ok(Math.hypot(e - OE, n - ON) <= 8 + 0.15);
    assert.equal(set.base[b * 3 + 1], 1.5);
    assert.ok(set.seed[b] >= 0 && set.seed[b] < 1);
  }
});

test("blades over ground with no height are dropped and counted, never placed at a guess", () => {
  const all = placeBlades({ ...base, lawnAt: () => true, radiusM: 8, cap: 50_000 });
  const holey = placeBlades({ ...base, lawnAt: () => true, radiusM: 8, cap: 50_000, groundAt: (e) => (e < 2 ? NaN : 1.5) });
  assert.ok(holey.dropped > 0);
  assert.equal(holey.count + holey.dropped, all.count);
  for (let b = 0; b < holey.count; b++) assert.ok(holey.base[b * 3] >= 2);
});

test("placement is deterministic", () => {
  const a = placeBlades({ ...base, lawnAt: east, radiusM: 3, cap: 5_000 });
  const b = placeBlades({ ...base, lawnAt: east, radiusM: 3, cap: 5_000 });
  assert.deepEqual(a.base, b.base);
  assert.deepEqual(a.seed, b.seed);
});

test("a centre off the lattice snaps to the nearest vertex", () => {
  const a = placeBlades({ ...base, centreE: OE + 0.04, centreN: ON - 0.04, lawnAt: east, radiusM: 3, cap: 5_000 });
  const b = placeBlades({ ...base, lawnAt: east, radiusM: 3, cap: 5_000 });
  assert.deepEqual(a.base, b.base);
});

test("reach: lean + wind + half the width; wind reach is strength x (a1 + a2)", () => {
  assert.equal(bladeReach(0), BLADE.leanMax + BLADE.width / 2);
  assert.ok(Math.abs(bladeReach(0.2) - (BLADE.leanMax + BLADE.width / 2 + 0.2 * (WIND_DEFAULT.a1 + WIND_DEFAULT.a2))) < 1e-12);
});

test("grass radius: 8 m on a phone, 15 m on a laptop", () => {
  assert.equal(grassRadiusM(true), 8);
  assert.equal(grassRadiusM(false), 15);
});
