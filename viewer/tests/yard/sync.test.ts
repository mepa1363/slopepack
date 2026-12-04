// Optimistic apply, debounce, rebase on 409, back-off and the offline queue (M1-06), against a fake
// server and a fake clock.
import test from "node:test";
import assert from "node:assert/strict";
import { Sync, ApiError, type Transport, type Clock, type ServerDesign } from "../../src/yard/engine/sync.ts";
import { applyOp } from "../../src/yard/doc/apply.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import { emptyDoc, type Doc } from "../../src/yard/doc/document.ts";

const id = (n: number): string => n.toString(16).padStart(32, "0");
const SQUARE = { type: "Polygon", coordinates: [[[705002, 5659022], [705012, 5659022], [705012, 5659030], [705002, 5659030], [705002, 5659022]]] };
const stamp = (n: number) => ({
  op: "add", op_id: id(n), origin: "hand", at: "2026-12-02", target: "stamp", id: id(0x500 + n), kind: "terrace",
  option: "A", geometry_projected: structuredClone(SQUARE), values: { level_m: { v: 1000 + n, src: "default" } },
});
const BASE: Doc = emptyDoc({ A: "Patio" });

class FakeClock implements Clock {
  now = 0;
  private timers: { at: number; fn: () => void; handle: number }[] = [];
  private next = 1;
  setTimeout(fn: () => void, ms: number): number {
    const handle = this.next++;
    this.timers.push({ at: this.now + ms, fn, handle });
    return handle;
  }
  clearTimeout(handle: unknown): void {
    this.timers = this.timers.filter((t) => t.handle !== handle);
  }
  /** Move time forward, running the timers that fall due. */
  advance(ms: number): void {
    this.now += ms;
    for (const t of this.timers.filter((t) => t.at <= this.now).sort((a, b) => a.at - b.at)) {
      this.timers = this.timers.filter((x) => x !== t);
      t.fn();
    }
  }
  get pending(): number {
    return this.timers.length;
  }
}

class FakeStorage {
  data = new Map<string, string>();
  getItem(key: string): string | null { return this.data.get(key) ?? null; }
  setItem(key: string, value: string): void { this.data.set(key, value); }
  removeItem(key: string): void { this.data.delete(key); }
}

class FakeServer implements Transport {
  revision = 0;
  log: any[] = [];
  gets = 0;
  posts: any[] = [];
  failNext: Error | null = null;
  /** When set, the next post first sees this op appended by another client. */
  foreign: any = null;
  failGet: Error | null = null;
  onGet: (() => void) | null = null;
  /** When set, the next post records its body, then waits on this once. */
  gate: Promise<void> | null = null;
  get doc(): Doc {
    return this.log.reduce((doc, op) => applyOp(doc, op), BASE);
  }
  async get(): Promise<ServerDesign> {
    this.gets += 1;
    if (this.failGet) { const err = this.failGet; this.failGet = null; throw err; }
    const hook = this.onGet;
    this.onGet = null;
    if (hook) hook();
    return { revision: this.revision, base: BASE, log: structuredClone(this.log), cursor: this.log.length };
  }
  async post(body: { expected_revision: number; base_cursor?: number; ops: any[] }) {
    this.posts.push(structuredClone(body));
    const gate = this.gate;
    this.gate = null;
    if (gate) await gate;
    if (this.failNext) { const err = this.failNext; this.failNext = null; throw err; }
    if (this.foreign) { this.log.push(this.foreign); this.revision += 1; this.foreign = null; }
    if (body.expected_revision !== this.revision) throw new ApiError(409, "stale_revision", this.revision);
    this.log = [...this.log.slice(0, body.base_cursor ?? this.log.length), ...structuredClone(body.ops)];
    this.revision += 1;
    return { revision: this.revision, cursor: this.log.length, engine_values: {} };
  }
}

async function setup(server = new FakeServer(), storage = new FakeStorage(), clock = new FakeClock()) {
  const sync = new Sync({ transport: server, storage, clock, key: "p1" });
  await sync.load();
  return { sync, server, storage, clock };
}

test("a 409 with a foreign op X: one GET, two posts, the final document is the server's, log is [X, Y]", async () => {
  const { sync, server, clock } = await setup();
  const X = stamp(1), Y = stamp(2);
  server.foreign = X;
  sync.dispatch(Y);
  assert.equal(sync.history.doc.stamps.length, 1); // optimistic: applied at once
  const getsBefore = server.gets;
  clock.advance(300);
  await sync.whenIdle();
  assert.equal(server.gets - getsBefore, 1);
  assert.equal(server.posts.length, 2);
  assert.deepEqual(server.log.map((op) => op.op_id), [X.op_id, Y.op_id]);
  assert.equal(canonicalJson(sync.history.doc), canonicalJson(server.doc));
  assert.equal(sync.status, "saved");
});

test("a transport failure leaves Y in storage and a new sync posts it exactly once", async () => {
  const server = new FakeServer(), storage = new FakeStorage();
  const first = await setup(server, storage);
  const Y = stamp(2);
  server.failNext = new TypeError("Failed to fetch");
  first.sync.dispatch(Y);
  first.clock.advance(300);
  await first.sync.whenIdle();
  assert.equal(first.sync.status, "offline");
  assert.ok([...storage.data.values()].join("").includes(Y.op_id));
  assert.equal(server.log.length, 0);
  const second = await setup(server, storage);
  assert.equal(second.sync.history.doc.stamps.length, 1); // restored
  second.sync.flush();
  await second.sync.whenIdle();
  assert.deepEqual(server.log.map((op) => op.op_id), [Y.op_id]);
  assert.equal(server.posts.length, 2); // the failed try, then the one that landed
  second.sync.flush();
  await second.sync.whenIdle();
  assert.equal(server.log.length, 1);
});

test("the debounce posts once for a burst of ops", async () => {
  const { sync, server, clock } = await setup();
  sync.dispatch(stamp(1));
  clock.advance(200);
  sync.dispatch(stamp(2));
  clock.advance(200);
  assert.equal(server.posts.length, 0);
  clock.advance(100);
  await sync.whenIdle();
  assert.equal(server.posts.length, 1);
  assert.equal(server.posts[0].ops.length, 2);
});

test("undo then redo before a post stays saved and posts nothing", async () => {
  const { sync, server, clock } = await setup();
  sync.dispatch(stamp(1));
  sync.dispatch(stamp(2));
  sync.flush();
  await sync.whenIdle();
  const posts = server.posts.length;
  sync.undo();
  sync.redo();
  assert.equal(sync.status, "saved");
  clock.advance(300);
  await sync.whenIdle();
  assert.equal(server.posts.length, posts);
});

test("a redo during an in-flight undo is not saved, and a reload still has both ops", async () => {
  const server = new FakeServer(), storage = new FakeStorage();
  const first = await setup(server, storage);
  first.sync.dispatch(stamp(1));
  first.sync.dispatch(stamp(2));
  first.sync.flush();
  await first.sync.whenIdle();
  assert.deepEqual(ids(server.log), [id(1), id(2)]);

  server.gate = new Promise<void>(() => {});
  first.sync.undo();
  first.sync.flush();
  assert.equal(server.posts.at(-1).base_cursor, 1);
  assert.deepEqual(ids(server.log), [id(1), id(2)]);

  let notes = 0;
  first.sync.onChange = () => { notes += 1; };
  first.sync.redo();
  assert.equal(first.sync.status, "saving");
  assert.equal(notes, 1);
  const stored = JSON.parse(storage.getItem("p1") ?? "null");
  assert.ok(stored);
  assert.ok(JSON.stringify(stored.ops).includes(id(2)));
  assert.equal(stored.confirmed.includes(id(2)), false);

  server.log = server.log.slice(0, 1);
  server.revision += 1;
  const second = await setup(server, storage);
  second.clock.advance(300);
  await second.sync.whenIdle();
  assert.deepEqual(ids(server.log), [id(1), id(2)]);
  assert.equal(second.sync.status, "saved");
  assert.equal(canonicalJson(second.sync.history.doc), canonicalJson(server.doc));
});

test("undo is a base_cursor post and redo is a re-post", async () => {
  const { sync, server, clock } = await setup();
  sync.dispatch(stamp(1));
  sync.dispatch(stamp(2));
  sync.flush();
  await sync.whenIdle();
  sync.undo();
  sync.flush();
  await sync.whenIdle();
  assert.equal(server.log.length, 1);
  assert.equal(server.posts.at(-1).base_cursor, 1);
  sync.redo();
  sync.flush();
  await sync.whenIdle();
  assert.deepEqual(server.log.map((op) => op.op_id), [id(1), id(2)]);
  assert.equal(canonicalJson(sync.history.doc), canonicalJson(server.doc));
  assert.equal(clock.pending, 0);
});

test("busy backs off without rebasing and then succeeds", async () => {
  const { sync, server, clock } = await setup();
  server.failNext = new ApiError(409, "busy");
  const getsBefore = server.gets;
  sync.dispatch(stamp(1));
  clock.advance(300);
  await sync.whenIdle();
  assert.equal(sync.status, "retrying");
  assert.equal(server.gets, getsBefore);
  clock.advance(500);
  await sync.whenIdle();
  assert.equal(server.gets, getsBefore);
  assert.equal(server.log.length, 1);
  assert.equal(sync.status, "saved");
});

test("a refused op is rolled back to the server's document", async () => {
  const { sync, server, clock } = await setup();
  server.failNext = new ApiError(422, "no_option");
  sync.dispatch(stamp(1));
  clock.advance(300);
  await sync.whenIdle();
  assert.equal(sync.history.doc.stamps.length, 0);
  assert.equal(sync.lastRefusal, "no_option");
  assert.equal(sync.status, "saved");
});

const ids = (log: any[]): string[] => log.map((op) => op.op_id);

test("undo, then a foreign op, then a 409: the undone op is not replayed", async () => {
  const { sync, server, clock } = await setup();
  sync.dispatch(stamp(1));
  sync.dispatch(stamp(2));
  sync.flush();
  await sync.whenIdle();
  sync.undo(); // local desired = [1], server still [1,2]
  server.foreign = stamp(3); // lands before the undo post, so it 409s
  sync.flush();
  await sync.whenIdle();
  clock.advance(5000);
  await sync.whenIdle();
  assert.deepEqual(ids(server.log), [id(1), id(2), id(3)]); // the undo lost the race; nothing is replayed twice
  assert.equal(sync.undoLost, true);
  assert.equal(canonicalJson(sync.history.doc), canonicalJson(server.doc));
  assert.equal(sync.status, "saved");
});

test("another client's undo is adopted on rebase and not replayed", async () => {
  const { sync, server, clock } = await setup();
  sync.dispatch(stamp(1));
  sync.dispatch(stamp(2));
  sync.flush();
  await sync.whenIdle();
  server.log = [server.log[0]]; // someone else undid op 2
  server.revision += 1;
  sync.dispatch(stamp(3));
  clock.advance(300);
  await sync.whenIdle();
  assert.deepEqual(ids(server.log), [id(1), id(3)]);
  assert.equal(canonicalJson(sync.history.doc), canonicalJson(server.doc));
});

test("an op dispatched while the rebase GET is in flight is posted, not lost", async () => {
  const { sync, server, clock } = await setup();
  server.foreign = stamp(1);
  sync.dispatch(stamp(2));
  server.onGet = () => sync.dispatch(stamp(3));
  clock.advance(300);
  await sync.whenIdle();
  clock.advance(300);
  await sync.whenIdle();
  assert.deepEqual(ids(server.log), [id(1), id(2), id(3)]);
  assert.equal(canonicalJson(sync.history.doc), canonicalJson(server.doc));
});

test("a long queue goes up in chunks of at most 200 ops", async () => {
  const { sync, server } = await setup();
  sync.dispatch(stamp(1));
  // a design holds at most 100 stamps, so the rest of the queue is level changes to the first
  for (let n = 2; n <= 250; n += 1) {
    sync.dispatch({ op: "update", op_id: id(n), origin: "hand", at: "2026-12-02", id: id(0x500 + 1), values: { level_m: { v: 1000 + n, src: "user" } } });
  }
  sync.flush();
  await sync.whenIdle();
  assert.equal(server.log.length, 250);
  assert.deepEqual(server.posts.map((b) => b.ops.length), [200, 50]);
  assert.equal(sync.status, "saved");
});

test("a 429 keeps the queue and retries", async () => {
  const { sync, server, clock, storage } = await setup();
  server.failNext = new ApiError(429, "rate_limited");
  sync.dispatch(stamp(1));
  clock.advance(300);
  await sync.whenIdle();
  assert.equal(sync.status, "offline");
  assert.equal(sync.history.doc.stamps.length, 1);
  assert.ok([...storage.data.values()].join("").includes(id(1)));
  clock.advance(500);
  await sync.whenIdle();
  assert.deepEqual(ids(server.log), [id(1)]);
});

test("a failed GET during a rebase backs off and recovers", async () => {
  const { sync, server, clock } = await setup();
  server.foreign = stamp(1);
  server.failGet = new TypeError("Failed to fetch");
  sync.dispatch(stamp(2));
  clock.advance(300);
  await sync.whenIdle();
  assert.equal(sync.status, "offline");
  clock.advance(500);
  await sync.whenIdle();
  clock.advance(500);
  await sync.whenIdle();
  assert.deepEqual(ids(server.log), [id(1), id(2)]);
  assert.equal(sync.status, "saved");
});

test("a reload restores the stored log with its undo, and posts it with no manual flush", async () => {
  const server = new FakeServer(), storage = new FakeStorage();
  const first = await setup(server, storage);
  first.sync.dispatch(stamp(1));
  first.sync.dispatch(stamp(2));
  first.sync.flush();
  await first.sync.whenIdle();
  server.failNext = new TypeError("Failed to fetch");
  first.sync.undo();
  first.sync.flush();
  await first.sync.whenIdle(); // undo not posted; stored
  const second = await setup(server, storage);
  assert.equal(second.sync.history.doc.stamps.length, 1); // the undo survived the reload
  second.clock.advance(300);
  await second.sync.whenIdle();
  assert.deepEqual(ids(server.log), [id(1)]);
  assert.equal(second.sync.status, "saved");
});
