// Run with: node --test tests/yard/loop.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { createLoop, type FrameClock } from "../../src/yard/render/loop.ts";

class FakeClock implements FrameClock {
  t = 0;
  private next = 1;
  private queue = new Map<number, (t: number) => void>();
  now(): number {
    return this.t;
  }
  request(cb: (t: number) => void): number {
    const id = this.next++;
    this.queue.set(id, cb);
    return id;
  }
  cancel(id: number): void {
    this.queue.delete(id);
  }
  get pending(): number {
    return this.queue.size;
  }
  tick(ms = 16): void {
    this.t += ms;
    const due = [...this.queue.values()];
    this.queue.clear();
    for (const cb of due) cb(this.t);
  }
}

test("three invalidate() calls in one tick draw exactly one frame", () => {
  const clock = new FakeClock();
  const loop = createLoop(() => {}, clock);
  loop.invalidate();
  loop.invalidate();
  loop.invalidate();
  assert.equal(clock.pending, 1);
  clock.tick();
  assert.equal(loop.frames, 1);
  assert.equal(clock.pending, 0);
});

test("no invalidation for one second draws no frames", () => {
  const clock = new FakeClock();
  const loop = createLoop(() => {}, clock);
  for (let i = 0; i < 63; i++) clock.tick();
  assert.equal(clock.t >= 1000, true);
  assert.equal(loop.frames, 0);
  loop.invalidate();
  clock.tick();
  const after = loop.frames;
  for (let i = 0; i < 63; i++) clock.tick();
  assert.equal(loop.frames, after);
});

test("a tween keeps frames coming until it finishes, then the loop goes idle", () => {
  const clock = new FakeClock();
  const loop = createLoop(() => {}, clock);
  let calls = 0;
  loop.tween(() => ++calls < 3);
  clock.tick();
  clock.tick();
  clock.tick();
  assert.equal(loop.frames, 3);
  assert.equal(clock.pending, 0);
  assert.equal(loop.pending, false);
});

test("the canceller returned by tween() stops it", () => {
  const clock = new FakeClock();
  const loop = createLoop(() => {}, clock);
  let calls = 0;
  const cancel = loop.tween(() => {
    calls++;
    return true;
  });
  clock.tick();
  cancel();
  clock.tick();
  clock.tick();
  assert.equal(calls, 1);
  assert.equal(loop.frames, 2);
  assert.equal(clock.pending, 0);
});

test("invalidate() from inside the render callback schedules exactly one more frame", () => {
  const clock = new FakeClock();
  let n = 0;
  const loop = createLoop(() => {
    if (n++ === 0) loop.invalidate();
  }, clock);
  loop.invalidate();
  clock.tick();
  assert.equal(clock.pending, 1);
  clock.tick();
  assert.equal(loop.frames, 2);
  assert.equal(clock.pending, 0);
});

test("dispose() cancels the pending frame", () => {
  const clock = new FakeClock();
  const loop = createLoop(() => {}, clock);
  loop.invalidate();
  loop.dispose();
  assert.equal(clock.pending, 0);
  loop.invalidate();
  assert.equal(clock.pending, 0);
});

test("the frame time is the wait from the request, so idle time before a request never counts", () => {
  const clock = new FakeClock();
  const seen: number[] = [];
  const loop = createLoop((_now, dt) => void seen.push(dt), clock);
  loop.invalidate();
  clock.tick(16);
  clock.t += 5000; // idle
  loop.invalidate();
  clock.tick(16);
  assert.deepEqual(seen, [16, 16]);
});

test("ambient motion stops requesting frames after 10 s without input", () => {
  const clock = new FakeClock();
  const loop = createLoop(() => {}, clock);
  loop.setAmbient(true);
  for (let i = 0; i < 625; i++) clock.tick(16);
  assert.equal(clock.t, 10_000);
  assert.equal(loop.frames, 625); // the last frame drew at t = 10 000
  assert.equal(loop.pending, false);
  clock.tick(100); // t = 10 100
  assert.equal(clock.pending, 0);
  assert.equal(loop.frames, 625);
  assert.equal(loop.ambientMs, 10_000);
});

test("input() restarts the idle window and ambient time counts only drawn frames", () => {
  const clock = new FakeClock();
  const loop = createLoop(() => {}, clock);
  loop.setAmbient(true);
  for (let i = 0; i < 625; i++) clock.tick(16);
  clock.t = 20_000; // ten idle seconds pass with nothing scheduled
  loop.invalidate(); // a plain redraw request is not input: it draws once and ambient stays asleep
  clock.tick(16);
  assert.equal(clock.pending, 0);
  loop.input();
  assert.equal(clock.pending, 1);
  clock.tick(16);
  assert.equal(clock.pending, 1);
  assert.equal(loop.ambientMs, 10_000 + 16);
});

test("a frame whose render takes time still advances the wind clock by the frame interval", () => {
  const clock = new FakeClock();
  const loop = createLoop(() => { clock.t += 8; }, clock); // each render burns 8 ms of wall time
  loop.setAmbient(true);
  for (let i = 0; i < 3; i++) { const t = clock.t; clock.tick(16); clock.t = Math.max(clock.t, t + 16); }
  assert.ok(loop.ambientMs >= 16 * 3 - 8, `ambientMs ${loop.ambientMs}`);
});

test("ambient off: a frame never reschedules itself", () => {
  const clock = new FakeClock();
  const loop = createLoop(() => {}, clock);
  loop.invalidate();
  clock.tick();
  assert.equal(clock.pending, 0);
  assert.equal(loop.ambientMs, 0);
});

test("settle(n) draws exactly n more frames after the last invalidate, then idles (M9-02, TRAA convergence)", () => {
  const clock = new FakeClock();
  const frames: number[] = [];
  const loop = createLoop(now => frames.push(now), clock);
  loop.settle(3);
  for (let i = 0; i < 10; i++) clock.tick(16);
  assert.equal(frames.length, 3);
  assert.equal(loop.pending, false);
  loop.settle(0); // nothing to settle: no frame
  clock.tick(16);
  assert.equal(frames.length, 3);
});
