// Run with: node --test tests/yard/steps.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { stepLayout } from "../../src/yard/kernel/steps.ts";

const fx = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/grading/steps.json", import.meta.url), "utf8"));

test("step layout matches the shared fixture (1.02 m rise: 6 risers of 0.170, 5 treads, run 1.50 m)", () => {
  for (const c of fx.cases) {
    const l = stepLayout(c.rise_m, c.max_riser_m, c.tread_m, c.landing_every_n);
    assert.equal(l.risers, c.risers);
    assert.ok(Math.abs(l.riser_m - c.riser_m) < 1e-9);
    assert.equal(l.treads, c.treads);
    assert.ok(Math.abs(l.run_m - c.run_m) < 1e-9);
    assert.equal(l.landings, c.landings);
  }
});

test("bad inputs are refused", () => {
  assert.throws(() => stepLayout(1, 0, 0.3));
  assert.throws(() => stepLayout(1, 0.17, 0));
  assert.throws(() => stepLayout(NaN, 0.17, 0.3));
  assert.throws(() => stepLayout(1, NaN, 0.3));
});
