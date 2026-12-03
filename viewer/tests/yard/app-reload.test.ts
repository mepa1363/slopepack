// APP-02: autosave survives a reload. A fake server and a fake clock; "reload" is a new Sync on the same storage.
import test from "node:test";
import assert from "node:assert/strict";
import { Sync, ApiError, type Transport, type Clock, type ServerDesign } from "../../src/yard/engine/sync.ts";
import { applyOp } from "../../src/yard/doc/apply.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { createStore } from "../../src/yard/app/store.ts";

const hex = (n: number): string => n.toString(16).padStart(32, "0");
const SQUARE = { type: "Polygon", coordinates: [[[705002, 5659022], [705012, 5659022], [705012, 5659030], [705002, 5659030], [705002, 5659022]]] };
const stamp = (n: number) => ({
  op: "add", op_id: hex(n), origin: "hand", at: "2026-12-03", target: "stamp", id: hex(0x500 + n), kind: "terrace",
  option: "A", geometry_projected: structuredClone(SQUARE), values: { level_m: { v: 1000 + n, src: "default" } },
});
class Clk implements Clock {
  now = 0;
  private timers: { at: number; fn: () => void }[] = [];
  setTimeout(fn: () => void, ms: number) { const t = { at: this.now + ms, fn }; this.timers.push(t); return t; }
  clearTimeout(h: unknown) { this.timers = this.timers.filter((t) => t !== h); }
  advance(ms: number) {
    this.now += ms;
    for (const t of this.timers.filter((t) => t.at <= this.now)) { this.timers = this.timers.filter((x) => x !== t); t.fn(); }
  }
}
class Storage {
  data = new Map<string, string>();
  getItem(k: string) { return this.data.get(k) ?? null; }
  setItem(k: string, v: string) { this.data.set(k, v); }
  removeItem(k: string) { this.data.delete(k); }
}
class Server implements Transport {
  revision = 0;
  log: any[] = [];
  down = false;
  async get(): Promise<ServerDesign> {
    return { revision: this.revision, base: emptyDoc({ A: "Patio" }), log: structuredClone(this.log), cursor: this.log.length };
  }
  async post(body: { expected_revision: number; base_cursor?: number; ops: unknown[] }) {
    if (this.down) throw new TypeError("network down");
    if (body.expected_revision !== this.revision) throw new ApiError(409, "stale_revision", this.revision);
    if (body.base_cursor !== undefined) this.log.length = body.base_cursor; // an undo: the server drops what is after it
    this.log.push(...structuredClone(body.ops));
    this.revision += 1;
    return { revision: this.revision, cursor: this.log.length, engine_values: {} };
  }
}
const open = async (server: Server, storage: Storage, clock: Clk) => {
  const store = createStore(new Sync({ transport: server, storage, clock, key: "k" }), "medium");
  await store.load();
  return store;
};

test("an edit is posted after the debounce and a reload finds the same document", async () => {
  const server = new Server(), storage = new Storage(), clock = new Clk();
  const first = await open(server, storage, clock);
  first.dispatch(stamp(1));
  assert.equal(first.state.saveStatus, "dirty");
  clock.advance(300);
  await first.sync.whenIdle();
  assert.equal(first.state.saveStatus, "saved");
  assert.deepEqual(server.log.map((o) => o.op_id), [hex(1)]);
  const second = await open(server, storage, new Clk());
  assert.equal(canonicalJson(second.state.doc), canonicalJson(first.state.doc));
  assert.equal(second.state.doc.stamps.length, 1);
});

test("an edit made offline is kept across a reload and posted when the server is back", async () => {
  const server = new Server(), storage = new Storage(), clock = new Clk();
  const first = await open(server, storage, clock);
  server.down = true;
  first.dispatch(stamp(1));
  clock.advance(300);
  await first.sync.whenIdle();
  assert.equal(first.state.saveStatus, "offline");
  assert.deepEqual(server.log, []);
  server.down = false;
  const clock2 = new Clk();
  const second = await open(server, storage, clock2); // the reload
  assert.equal(second.state.doc.stamps.length, 1);
  clock2.advance(300);
  await second.sync.whenIdle();
  assert.deepEqual(server.log.map((o) => o.op_id), [hex(1)]);
  assert.equal(second.state.saveStatus, "saved");
  assert.equal(canonicalJson(second.state.doc), canonicalJson(applyOp(emptyDoc({ A: "Patio" }), stamp(1))));
});

test("undo is saved too: the reload shows the undone document", async () => {
  const server = new Server(), storage = new Storage(), clock = new Clk();
  const first = await open(server, storage, clock);
  first.dispatch(stamp(1));
  clock.advance(300);
  await first.sync.whenIdle();
  first.undo();
  clock.advance(300);
  await first.sync.whenIdle();
  const second = await open(server, storage, new Clk());
  assert.equal(second.state.doc.stamps.length, 0);
});
