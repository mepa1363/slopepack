// Run with: node --test tests/yard/tiers.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { PHONE_DPR, LAPTOP_DPR, TIERS, chooseTier, createDprController } from "../../src/yard/render/tiers.ts";

const run = (ctl: ReturnType<typeof createDprController>, series: [number, number][]) => {
  const changes: { frame: number; dpr: number }[] = [];
  let frame = 0;
  for (const [ms, n] of series) {
    for (let i = 0; i < n; i++) {
      frame++;
      const before = ctl.dpr;
      ctl.push(ms);
      if (ctl.dpr !== before) changes.push({ frame, dpr: ctl.dpr });
    }
  }
  return changes;
};

test("40 ms x 30 then 12 ms x 120: DPR steps down once, then up once, and nothing else", () => {
  const ctl = createDprController(PHONE_DPR);
  assert.equal(ctl.dpr, 1.75);
  assert.deepEqual(run(ctl, [[40, 30], [12, 120]]), [{ frame: 30, dpr: 1.5 }, { frame: 150, dpr: 1.75 }]);
});

test("alternating slow and fast frames sit inside the hysteresis band and never change DPR", () => {
  const ctl = createDprController(PHONE_DPR);
  const series: [number, number][] = [];
  for (let i = 0; i < 100; i++) series.push([40, 1], [12, 1]);
  assert.deepEqual(run(ctl, series), []);
});

test("DPR never leaves its range", () => {
  const ctl = createDprController(PHONE_DPR);
  run(ctl, [[80, 2000]]);
  assert.equal(ctl.dpr, 1);
  run(ctl, [[8, 4000]]);
  assert.equal(ctl.dpr, 1.75);
});

test("after a step the window must refill before the next step", () => {
  const ctl = createDprController(PHONE_DPR);
  const steps = run(ctl, [[80, 100]]);
  assert.deepEqual(steps.map(s => s.frame), [30, 60, 90]);
  assert.deepEqual(steps.map(s => s.dpr), [1.5, 1.25, 1]);
});

test("laptops range from 1.0 to 2.0", () => {
  assert.deepEqual([LAPTOP_DPR.min, LAPTOP_DPR.max], [1, 2]);
  assert.equal(createDprController(LAPTOP_DPR).dpr, 2);
});

test("a device pixel ratio below the maximum is the starting point", () => {
  assert.equal(createDprController({ ...PHONE_DPR, start: 1.25 }).dpr, 1.25);
});

test("tier is chosen from backend, memory and a micro-benchmark, and every tier has its caps", () => {
  assert.equal(chooseTier({ backend: "webgpu", deviceMemory: 8, microBenchMs: 4, phone: false }), "high");
  assert.equal(chooseTier({ backend: "webgl2", deviceMemory: 8, microBenchMs: 4, phone: false }), "medium");
  assert.equal(chooseTier({ backend: "webgpu", deviceMemory: 2, microBenchMs: 4, phone: true }), "low");
  assert.equal(chooseTier({ backend: "webgpu", deviceMemory: 8, microBenchMs: 60, phone: true }), "low");
  assert.equal(chooseTier({ backend: "webgpu", deviceMemory: undefined, microBenchMs: 10, phone: true }), "medium");
  assert.equal(TIERS.low.gtao, false);
  assert.equal(TIERS.high.gtao, true);
  assert.equal(TIERS.low.shadowMap <= TIERS.medium.shadowMap && TIERS.medium.shadowMap <= TIERS.high.shadowMap, true);
});
