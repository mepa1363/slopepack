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

test("repeating the plan series: the ratio goes up once and is never tried again (no flip-flop)", () => {
  const ctl = createDprController(PHONE_DPR);
  const series: [number, number][] = [];
  for (let i = 0; i < 4; i++) series.push([40, 30], [12, 120]);
  const changes = run(ctl, series);
  assert.deepEqual(changes.map(c => c.dpr), [1.5, 1.75, 1.5, 1.25, 1]);
  assert.equal(changes.filter((c, i) => i > 0 && c.dpr > changes[i - 1].dpr).length, 1);
});

test("a closed loop where the frame time jumps by whole vsyncs settles instead of cycling", () => {
  const ctl = createDprController(PHONE_DPR);
  // 60 Hz: one vsync (16.7 ms) at 1.5 or below, three (50 ms) at 1.75.
  const frameMs = (dpr: number) => (dpr >= 1.75 ? 50 : 1000 / 60);
  const ups: number[] = [];
  let last = ctl.dpr;
  let t = 0;
  for (let i = 0; i < 20_000; i++) {
    const ms = frameMs(ctl.dpr);
    ctl.push(ms);
    t += ms;
    if (ctl.dpr > last) ups.push(t);
    last = ctl.dpr;
  }
  // Without the hold this is one up every few seconds for ever; with it the retries thin out
  // (10 s, 20 s, 40 s, ...), so a 5-minute run sees only a handful.
  assert.equal(ups.length >= 2 && ups.length <= 6, true);
  const gaps = ups.slice(1).map((u, i) => u - ups[i]);
  assert.equal(gaps.every((g, i) => i === 0 || g > gaps[i - 1]), true);
});

test("the ratio never goes above the device's own: max 1 stays at 1", () => {
  const ctl = createDprController({ min: 1, max: 1, step: 0.25 });
  run(ctl, [[8, 2000]]);
  assert.equal(ctl.dpr, 1);
});

test("an unmeasured micro-benchmark never earns the high tier; a measured one can", () => {
  assert.equal(chooseTier({ backend: "webgpu", deviceMemory: 16, microBenchMs: undefined, phone: false }), "medium");
  assert.equal(chooseTier({ backend: "webgpu", deviceMemory: 16, microBenchMs: 15, phone: false }), "high");
  assert.equal(chooseTier({ backend: "webgpu", deviceMemory: 16, microBenchMs: 15.1, phone: false }), "medium");
  assert.equal(chooseTier({ backend: "webgpu", deviceMemory: 16, microBenchMs: 30.1, phone: false }), "low");
  assert.equal(chooseTier({ backend: "webgpu", deviceMemory: 4, microBenchMs: 4, phone: false }), "high");
  assert.equal(chooseTier({ backend: "webgpu", deviceMemory: 3.9, microBenchMs: 4, phone: false }), "low");
});
