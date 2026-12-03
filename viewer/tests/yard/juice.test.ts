// Run with: node --test tests/yard/juice.test.ts. Juice: pop, grow-in, sounds, reduced motion (M4-11).
import test from "node:test";
import assert from "node:assert/strict";
import { animateGrowIn, animatePlacement, durations, growScale, MOTION, popScale, prefersReducedMotion } from "../../src/yard/render/juice.ts";
import { createSfx, SFX_MUTED_KEY, type SfxContext } from "../../src/yard/audio/sfx.ts";
import { createLoop, type FrameClock } from "../../src/yard/render/loop.ts";

class FakeClock implements FrameClock {
  t = 0;
  private next = 1;
  private queue = new Map<number, (t: number) => void>();
  now(): number { return this.t; }
  request(cb: (t: number) => void): number { const id = this.next++; this.queue.set(id, cb); return id; }
  cancel(id: number): void { this.queue.delete(id); }
  get pending(): number { return this.queue.size; }
  tick(ms = 16): void { this.t += ms; const due = [...this.queue.values()]; this.queue.clear(); for (const cb of due) cb(this.t); }
}

test("with reduced motion every tween duration is 0", () => {
  const d = durations(true);
  assert.deepEqual(Object.values(d), Object.values(d).map(() => 0));
  assert.equal(durations(false).popMs, 180);
  assert.equal(MOTION.growMs, 600);
  assert.equal(MOTION.groundMs, 250);
});

test("reduced motion: the commit sets the final scale and invalidates exactly one frame", () => {
  const clock = new FakeClock();
  const loop = createLoop(() => {}, clock);
  const seen: number[] = [];
  animatePlacement(loop, s => seen.push(s), true);
  assert.deepEqual(seen, [1]);
  clock.tick();
  assert.equal(loop.frames, 1);
  assert.equal(clock.pending, 0); // no tween left running
});

test("full motion: a pop runs for 180 ms and ends at exactly 1", () => {
  const clock = new FakeClock();
  const loop = createLoop(() => {}, clock);
  const seen: number[] = [];
  animatePlacement(loop, s => seen.push(s), false);
  let elapsed = 0;
  while (clock.pending && elapsed < 1000) { clock.tick(16); elapsed += 16; }
  assert.ok(elapsed - 16 >= 180 && elapsed - 16 < 180 + 16, `the pop took ${elapsed - 16} ms after its first frame`);
  assert.equal(seen[seen.length - 1], 1);
  assert.ok(Math.max(...seen) > 1, "it overshoots");
  assert.equal(clock.pending, 0);
});

test("pop curve: 0.6 at the start, peak 1.06, 1 at the end", () => {
  assert.equal(popScale(0), 0.6);
  assert.equal(popScale(1), 1);
  let peak = 0;
  for (let t = 0; t <= 1; t += 0.01) peak = Math.max(peak, popScale(t));
  assert.ok(Math.abs(peak - 1.06) < 1e-3, String(peak));
  assert.ok(Math.abs(growScale(0, 0.25) - 0.25) < 1e-12);
  assert.equal(growScale(1, 0.25), 1);
});

test("prefersReducedMotion reads the media query", () => {
  assert.equal(prefersReducedMotion(() => ({ matches: true })), true);
  assert.equal(prefersReducedMotion(() => ({ matches: false })), false);
  assert.equal(prefersReducedMotion(undefined), false);
});

function memory(): { getItem(k: string): string | null; setItem(k: string, v: string): void } {
  const m = new Map<string, string>();
  return { getItem: k => m.get(k) ?? null, setItem: (k, v) => void m.set(k, v) };
}

test("sounds are muted on the first visit, the choice is persisted, and nothing plays while muted", async () => {
  const storage = memory();
  const played: string[] = [];
  const ctx: SfxContext = { play: async url => void played.push(url) };
  const sfx = createSfx({ storage, makeContext: () => ctx, sounds: { place: "place.ogg" } });
  assert.equal(sfx.muted(), true);
  await sfx.play("place");
  assert.deepEqual(played, []);
  sfx.setMuted(false);
  assert.equal(storage.getItem(SFX_MUTED_KEY), "0");
  await sfx.play("place");
  assert.deepEqual(played, ["place.ogg"]);
  const again = createSfx({ storage, makeContext: () => ctx, sounds: { place: "place.ogg" } });
  assert.equal(again.muted(), false);
});

test("the audio context is made only on the first play after unmuting; a missing sound file is a no-op", async () => {
  let made = 0;
  const sfx = createSfx({ storage: memory(), makeContext: () => { made++; return { play: async () => {} }; }, sounds: {} });
  sfx.setMuted(false);
  assert.equal(made, 0);
  await sfx.play("place"); // no file for it
  assert.equal(made, 0);
});

test("a cancelled pop stops writing; a grow-in runs 600 ms from the nursery size to 1", () => {
  const clock = new FakeClock();
  const loop = createLoop(() => {}, clock);
  const seen: number[] = [];
  const cancel = animatePlacement(loop, s => seen.push(s), false);
  clock.tick(16);
  cancel();
  const n = seen.length;
  clock.tick(16); clock.tick(16);
  assert.equal(seen.length, n);
  const grown: number[] = [];
  animateGrowIn(loop, s => grown.push(s), 0.2, false);
  let elapsed = 0;
  while (clock.pending && elapsed < 2000) { clock.tick(16); elapsed += 16; }
  assert.ok(elapsed - 16 >= 600 && elapsed - 16 < 600 + 16, `the grow-in took ${elapsed - 16} ms after its first frame`);
  assert.equal(grown[grown.length - 1], 1);
  assert.ok(grown[0] >= 0.2);
});

test("a sound that fails to play is reported, not thrown", async () => {
  const warned: unknown[] = [];
  const warn = console.warn;
  console.warn = (...a: unknown[]) => void warned.push(a);
  try {
    const sfx = createSfx({ storage: memory(), makeContext: () => ({ play: async () => { throw new Error("404"); } }), sounds: { place: "x.ogg" } });
    sfx.setMuted(false);
    await sfx.play("place");
    assert.equal(warned.length, 1);
  } finally {
    console.warn = warn;
  }
});
