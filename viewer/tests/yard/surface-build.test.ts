// Build surface wiring (SURF-build): placement ops, undo, redo, handles, selection pruning.
// Run with: node --test tests/yard/surface-build.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { Sync, type Transport, type Clock, type ServerDesign } from "../../src/yard/engine/sync.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { createStore } from "../../src/yard/app/store.ts";
import { createBuildController } from "../../src/yard/app/surfaces/build/controller.ts";
import { fromFrame } from "../../src/yard/interact/snap.ts";

const clock: Clock = { setTimeout: () => 1, clearTimeout: () => {} };
const storage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const transport = (): Transport => ({
  get: async (): Promise<ServerDesign> => ({ revision: 0, base: emptyDoc({ A: "Patio" }), log: [], cursor: 0 }),
  post: async (b) => ({ revision: 1, cursor: b.ops.length, engine_values: {} }),
});
const FRAME = { origin: [705000, 5659000] as [number, number], headingDeg: 20 };
let n = 0;
const mint = (): string => (++n).toString(16).padStart(32, "0");
async function setup() {
  n = 0;
  const store = createStore(new Sync({ transport: transport(), storage, clock, key: "t" }), "medium");
  await store.load();
  const ctl = createBuildController({ store, mint, today: () => "2026-12-03", site: { frame: FRAME, segments: [] } });
  return { store, ctl };
}

test("placing a deck emits exactly one add, snapped to the house-frame grid, and selects it", async () => {
  const { store, ctl } = await setup();
  ctl.pick("deck");
  ctl.move(fromFrame(FRAME, [1.13, 2.38]), { alt: false });
  const before = canonicalJson(store.state.doc);
  const id = ctl.place();
  const objs = store.state.doc.objects;
  assert.equal(objs.length, 1);
  assert.equal(objs[0].id, id);
  assert.equal(objs[0].kind, "deck");
  assert.equal(objs[0].option, "A");
  assert.deepEqual(store.state.selection, [id]);
  assert.ok(Object.values(objs[0].params).every((p) => p.source === "default"));
  const c = ctl.ghostCentre()!;
  const want = fromFrame(FRAME, [1.25, 2.5]);
  assert.ok(Math.abs(c[0] - want[0]) < 1e-9 && Math.abs(c[1] - want[1]) < 1e-9);
  // undo removes exactly what was placed; redo brings back the same id; selection stays pruned
  store.undo();
  assert.equal(canonicalJson(store.state.doc), before);
  assert.deepEqual(store.state.selection, []);
  store.redo();
  assert.equal(store.state.doc.objects[0].id, id);
  assert.deepEqual(store.state.selection, []);
});

test("place without a ghost position throws and emits nothing", async () => {
  const { store, ctl } = await setup();
  ctl.pick("deck");
  assert.throws(() => ctl.place(), /Move the pointer/);
  assert.equal(store.state.doc.objects.length, 0);
});

test("disarm while a ghost is parked emits no op", async () => {
  const { store, ctl } = await setup();
  ctl.pick("deck");
  ctl.move([705001, 5659001], { alt: false });
  const v = store.state.version;
  ctl.cancel();
  assert.equal(store.state.version, v);
  assert.equal(ctl.picked(), null);
});

test("an edge drag of 0.37 m is one update of 0.25 m, one undo step", async () => {
  const { store, ctl } = await setup();
  ctl.pick("deck");
  ctl.move(fromFrame(FRAME, [0, 0]), { alt: false });
  const id = ctl.place();
  const before = canonicalJson(store.state.doc);
  const o = store.state.doc.objects.find((x) => x.id === id)!;
  const w = o.params.width_m.value as number;
  ctl.beginHandle(id, "edge", 0);
  ctl.dragHandle(0.37, {});
  ctl.endHandle();
  const after = store.state.doc.objects.find((x) => x.id === id)!;
  const l = o.params.length_m.value as number;
  const dw = (after.params.width_m.value as number) - w, dl = (after.params.length_m.value as number) - l;
  assert.notEqual(canonicalJson(store.state.doc), before);
  assert.ok(Math.abs(dw + dl - 0.25) < 1e-9, `grew by ${dw + dl}, expected exactly 0.25`);
  store.undo();
  assert.equal(canonicalJson(store.state.doc), before);
});

test("a zero drag emits no op", async () => {
  const { store, ctl } = await setup();
  ctl.pick("deck");
  ctl.move([705001, 5659001], { alt: false });
  const id = ctl.place();
  const v = store.state.version;
  ctl.beginHandle(id, "edge", 0);
  ctl.dragHandle(0.05, {});
  ctl.endHandle();
  assert.equal(store.state.version, v);
});

test("remove deletes the object and prunes the selection", async () => {
  const { store, ctl } = await setup();
  ctl.pick("pergola");
  ctl.move([705001, 5659001], { alt: false });
  const id = ctl.place();
  ctl.remove(id);
  assert.equal(store.state.doc.objects.length, 0);
  assert.deepEqual(store.state.selection, []);
});
