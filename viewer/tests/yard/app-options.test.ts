// APP-02: the option ribbons act on the store: create, duplicate, rename, delete, switch.
import test from "node:test";
import assert from "node:assert/strict";
import { Sync, type Transport, type Clock, type ServerDesign } from "../../src/yard/engine/sync.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { createStore } from "../../src/yard/app/store.ts";
import { createOptions } from "../../src/yard/app/options.ts";

const throwsRange = (fn: () => unknown): void => {
  let caught: unknown = null;
  try { fn(); } catch (e) { caught = e; }
  assert.ok(caught instanceof RangeError);
};

let n = 0;
const mint = (): string => (++n).toString(16).padStart(32, "0");
const SQUARE = { type: "Polygon", coordinates: [[[705002, 5659022], [705012, 5659022], [705012, 5659030], [705002, 5659030], [705002, 5659022]]] };
const stamp = (id: string) => ({
  op: "add", op_id: mint(), origin: "hand", at: "2026-12-03", target: "stamp", id, kind: "terrace",
  option: "A", geometry_projected: structuredClone(SQUARE), values: { level_m: { v: 1001, src: "default" } },
});
const clock: Clock = { setTimeout: () => 1, clearTimeout: () => {} };
const storage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const transport: Transport = {
  get: async (): Promise<ServerDesign> => ({ revision: 0, base: emptyDoc({ A: "Patio" }), log: [], cursor: 0 }),
  post: async (b) => ({ revision: 1, cursor: b.ops.length, engine_values: {} }),
};
async function setup() {
  const store = createStore(new Sync({ transport, storage, clock, key: "o" }), "medium");
  await store.load();
  return { store, options: createOptions(store, { mint, now: () => "2026-12-03" }) };
}

test("after load the first option is active", async () => {
  const { store } = await setup();
  assert.equal(store.state.active, "A");
});

test("create adds the first free slot with its default name and makes it active", async () => {
  const { store, options } = await setup();
  options.create();
  assert.deepEqual(store.state.doc.options, { A: "Patio", B: "Option B" });
  assert.equal(store.state.active, "B");
});

test("duplicate copies A into B with new ids and the copy name", async () => {
  const { store, options } = await setup();
  const id = mint();
  store.dispatch(stamp(id));
  options.duplicate("A");
  assert.equal(store.state.doc.options.B, "Patio copy");
  const copies = store.state.doc.stamps.filter((s) => s.option === "B");
  assert.equal(copies.length, 1);
  assert.notEqual(copies[0].id, id);
  assert.equal(store.state.active, "B");
});

test("rename changes the name; a blank name is refused and changes nothing", async () => {
  const { store, options } = await setup();
  options.rename("A", "  Deck plan ");
  assert.equal(store.state.doc.options.A, "Deck plan");
  throwsRange(() => options.rename("A", "  "));
  assert.equal(store.state.doc.options.A, "Deck plan");
});

test("deleting the active option moves to the one left; undo brings it back with the same ids", async () => {
  const { store, options } = await setup();
  options.create();
  store.dispatch({ ...stamp(mint()), option: "B" });
  const before = store.state.doc.stamps.map((s) => s.id);
  options.remove("B");
  assert.equal(store.state.active, "A");
  assert.deepEqual(Object.keys(store.state.doc.options), ["A"]);
  store.undo();
  assert.deepEqual(store.state.doc.stamps.map((s) => s.id), before);
  assert.equal(store.state.doc.options.B, "Option B");
});

test("pick switches the active option and clears the selection", async () => {
  const { store, options } = await setup();
  options.create();
  store.select(["x"]);
  options.pick("A");
  assert.equal(store.state.active, "A");
  assert.deepEqual(store.state.selection, []);
});
