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
