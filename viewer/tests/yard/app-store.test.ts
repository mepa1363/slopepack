// The app store (APP-01): document + history through Sync, selection pruning, exact state.
import test from "node:test";
import assert from "node:assert/strict";
import { Sync, ApiError, type Transport, type Clock, type ServerDesign } from "../../src/yard/engine/sync.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { createStore } from "../../src/yard/app/store.ts";

const throwsMsg = (fn: () => unknown, text: string): void => {
  let caught: unknown = null;
  try { fn(); } catch (e) { caught = e; }
  assert.equal((caught as Error | null)?.message, text);
};
const id = (n: number): string => n.toString(16).padStart(32, "0");
const SQUARE = { type: "Polygon", coordinates: [[[705002, 5659022], [705012, 5659022], [705012, 5659030], [705002, 5659030], [705002, 5659022]]] };
const stamp = (n: number) => ({
  op: "add", op_id: id(n), origin: "hand", at: "2026-12-02", target: "stamp", id: id(0x500 + n), kind: "terrace",
  option: "A", geometry_projected: structuredClone(SQUARE), values: { level_m: { v: 1000 + n, src: "default" } },
});
const clock: Clock = { setTimeout: () => 1, clearTimeout: () => {} };
const storage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const transport = (): Transport => ({
  get: async (): Promise<ServerDesign> => ({ revision: 0, base: emptyDoc({ A: "Patio" }), log: [], cursor: 0 }),
  post: async (b) => ({ revision: 1, cursor: b.ops.length, engine_values: {} }),
});
const make = () => createStore(new Sync({ transport: transport(), storage, clock, key: "t" }), "medium");

test("the initial state is exact", () => {
  const s = make();
  assert.deepEqual({ ...s.state, doc: undefined }, {
    ready: false, doc: undefined, version: 0, active: null, saveStatus: "saved", verb: "shape", selection: [], tool: null, look: "stylized", tier: "medium",
  });
  assert.equal(canonicalJson(s.state.doc), canonicalJson(emptyDoc()));
});

test("dispatch before load throws", () => {
  throwsMsg(() => make().dispatch(stamp(1)), "design not loaded");
});

test("load adopts the server document; dispatch notifies once and matches history", async () => {
  const s = make();
  await s.load();
  assert.equal(s.state.ready, true);
  assert.deepEqual(s.state.doc.options, { A: "Patio" });
  let calls = 0;
  s.subscribe(() => { calls += 1; });
  const before = s.state.version;
  s.dispatch(stamp(1));
  assert.equal(calls, 1);
  assert.equal(s.state.version, before + 1);
  assert.equal(s.state.doc.stamps.length, 1);
  assert.equal(canonicalJson(s.state.doc), canonicalJson(s.sync.history.doc));
});

test("undo prunes a selection whose item is gone; redo does not resurrect it", async () => {
  const s = make();
  await s.load();
  s.dispatch(stamp(1));
  s.select([id(0x501)]);
  assert.deepEqual(s.state.selection, [id(0x501)]);
  s.undo();
  assert.deepEqual(s.state.selection, []);
  s.redo();
  assert.deepEqual(s.state.selection, []);
  assert.equal(s.state.doc.stamps.length, 1);
});

test("setVerb clears the tool and keeps the selection; unsubscribe stops calls", async () => {
  const s = make();
  await s.load();
  s.setTool("draw");
  s.select([]);
  s.setVerb("light");
  assert.equal(s.state.verb, "light");
  assert.equal(s.state.tool, null);
  let calls = 0;
  const off = s.subscribe(() => { calls += 1; });
  s.setLook("realistic");
  off();
  s.setLook("stylized");
  assert.equal(calls, 1);
});

test("a rebase or a refusal inside Sync reaches the store without a caller asking", async () => {
  const server: ServerDesign = { revision: 0, base: emptyDoc({ A: "Patio" }), log: [], cursor: 0 };
  let refuse = true;
  const t: Transport = {
    get: async () => structuredClone(server),
    post: async () => { if (refuse) { refuse = false; throw new ApiError(400, "invalid"); } return { revision: 1, cursor: 1, engine_values: {} }; },
  };
  const timers: (() => void)[] = [];
  const c: Clock = { setTimeout: (fn) => { timers.push(fn); return timers.length; }, clearTimeout: () => {} };
  const s = createStore(new Sync({ transport: t, storage, clock: c, key: "r" }), "medium");
  await s.load();
  s.dispatch(stamp(1));
  assert.equal(s.state.doc.stamps.length, 1);
  let calls = 0;
  s.subscribe(() => { calls += 1; });
  s.sync.flush(); // the server refuses the op: Sync drops it and adopts the server's log
  await s.sync.whenIdle();
  assert.equal(s.state.doc.stamps.length, 0);
  assert.ok(calls >= 1);
});
