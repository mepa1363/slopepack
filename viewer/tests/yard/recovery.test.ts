// Run with: node --test tests/yard/recovery.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { createRecovery, type Recoverable } from "../../src/studio/recovery.ts";

type Choice = "auto" | "webgl";
class FakeAdapter implements Recoverable {
  disposed: { releaseContext?: boolean } | null = null;
  readonly backend: "webgpu" | "webgl2";
  readonly id: number;
  constructor(backend: "webgpu" | "webgl2", id: number) {
    this.backend = backend;
    this.id = id;
  }
  async dispose(options?: { releaseContext?: boolean }): Promise<void> {
    this.disposed = options ?? {};
  }
}

function setup(opts: { failures?: number; backend?: "webgpu" | "webgl2"; disposedAfter?: number; maxRetries?: number } = {}) {
  const calls: Choice[] = [];
  const created: FakeAdapter[] = [];
  const adopted: FakeAdapter[] = [];
  const waits: number[] = [];
  const gaveUp: unknown[] = [];
  let disposed = false;
  let clock = 0;
  const recovery = createRecovery<FakeAdapter>({
    backend: () => opts.backend ?? "webgpu",
    create: async choice => {
      calls.push(choice);
      if (calls.length <= (opts.failures ?? 0)) throw new Error(`attempt ${calls.length} failed`);
      const adapter = new FakeAdapter(opts.backend ?? "webgpu", calls.length);
      created.push(adapter);
      if (opts.disposedAfter === calls.length) disposed = true; // the scene is disposed while the adapter is being built
      return adapter;
    },
    adopt: adapter => void adopted.push(adapter),
    onGiveUp: error => void gaveUp.push(error),
    isDisposed: () => disposed,
    wait: async ms => void waits.push(ms),
    now: () => clock,
    maxRetries: opts.maxRetries ?? 3,
  });
  return { recovery, advance: (ms: number) => { clock += ms; }, calls, created, adopted, waits, gaveUp, dispose: () => { disposed = true; } };
}

test("after a simulated loss the factory is called once and the new adapter is the one adopted", async () => {
  const s = setup();
  assert.equal(await s.recovery.recover(), true);
  assert.equal(s.calls.length, 1);
  assert.deepEqual(s.adopted, s.created);
  assert.equal(s.gaveUp.length, 0);
});

test("a WebGPU scene asks for auto, a WebGL 2 scene stays on WebGL", async () => {
  const gpu = setup({ backend: "webgpu" });
  await gpu.recovery.recover();
  assert.deepEqual(gpu.calls, ["auto"]);
  const gl = setup({ backend: "webgl2" });
  await gl.recovery.recover();
  assert.deepEqual(gl.calls, ["webgl"]);
});

test("a failed attempt is retried after a wait that grows, and the second try is adopted", async () => {
  const s = setup({ failures: 1 });
  assert.equal(await s.recovery.recover(), true);
  assert.equal(s.calls.length, 2);
  assert.deepEqual(s.waits, [500]);
  assert.equal(s.adopted.length, 1);
  assert.equal(s.adopted[0]!.id, 2);
});

test("after N failures it gives up once, and a later loss does not retry", async () => {
  const s = setup({ failures: 99, maxRetries: 3 });
  assert.equal(await s.recovery.recover(), false);
  assert.equal(s.calls.length, 3);
  assert.deepEqual(s.waits, [500, 1000]);
  assert.equal(s.gaveUp.length, 1);
  assert.equal(s.adopted.length, 0);
  assert.equal(await s.recovery.recover(), false);
  assert.equal(s.calls.length, 3); // no retry after giving up
  assert.equal(s.gaveUp.length, 1);
});

test("two losses at once share one recovery", async () => {
  const s = setup();
  const [a, b] = await Promise.all([s.recovery.recover(), s.recovery.recover()]);
  assert.deepEqual([a, b], [true, true]);
  assert.equal(s.calls.length, 1);
  assert.equal(s.adopted.length, 1);
});

test("a scene disposed while the new adapter is being built never adopts it and releases it", async () => {
  const s = setup({ disposedAfter: 1 });
  assert.equal(await s.recovery.recover(), false);
  assert.equal(s.adopted.length, 0);
  assert.deepEqual(s.created[0]!.disposed, { releaseContext: false });
  assert.equal(s.gaveUp.length, 0);
});

test("a scene disposed before the first attempt builds nothing, and one disposed during the wait stops retrying", async () => {
  const early = setup();
  early.dispose();
  assert.equal(await early.recovery.recover(), false);
  assert.equal(early.calls.length, 0);

  let disposed = false;
  let calls = 0;
  const recovery = createRecovery<FakeAdapter>({
    backend: () => "webgpu",
    create: async () => { calls++; throw new Error("no"); },
    adopt: () => { throw new Error("must not adopt"); },
    onGiveUp: () => { throw new Error("a disposed scene gets no banner"); },
    isDisposed: () => disposed,
    wait: async () => { disposed = true; },
    maxRetries: 3,
  });
  assert.equal(await recovery.recover(), false);
  assert.equal(calls, 1);
});

test("a loss right after a recovery shares the budget, so a scene that loses every frame stops", async () => {
  const s = setup({ maxRetries: 3 });
  assert.equal(await s.recovery.recover(), true); // attempt 1 of 3
  s.advance(1000); // lost again one second later, well inside the stable period
  assert.equal(await s.recovery.recover(), true); // attempt 2
  assert.deepEqual(s.waits, [500]); // the second recovery backs off before its first try
  s.advance(1000);
  assert.equal(await s.recovery.recover(), true); // attempt 3
  s.advance(1000);
  assert.equal(await s.recovery.recover(), false); // budget spent
  assert.equal(s.calls.length, 3);
  assert.equal(s.gaveUp.length, 1);
});

test("an adapter that stayed up for the stable period gets a fresh budget on the next loss", async () => {
  const s = setup({ maxRetries: 2 });
  await s.recovery.recover();
  s.advance(60_000);
  await s.recovery.recover();
  s.advance(60_000);
  assert.equal(await s.recovery.recover(), true);
  assert.equal(s.calls.length, 3);
  assert.equal(s.gaveUp.length, 0);
  assert.deepEqual(s.waits, []);
});
