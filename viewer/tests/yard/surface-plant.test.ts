// Plant surface wiring (SURF-build): single, hedge and bed placement as ops; one undo each.
// Run with: node --test tests/yard/surface-plant.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { Sync, type Transport, type Clock, type ServerDesign } from "../../src/yard/engine/sync.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import { createStore } from "../../src/yard/app/store.ts";
import { createBuildController } from "../../src/yard/app/surfaces/build/controller.ts";
import { createPlantController } from "../../src/yard/app/surfaces/plant/controller.ts";

const clock: Clock = { setTimeout: () => 1, clearTimeout: () => {} };
const storage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const transport = (): Transport => ({
  get: async (): Promise<ServerDesign> => ({ revision: 0, base: emptyDoc({ A: "Patio" }), log: [], cursor: 0 }),
  post: async (b) => ({ revision: 1, cursor: b.ops.length, engine_values: {} }),
});
let n = 0;
const mint = (): string => (++n).toString(16).padStart(32, "0");
const site = { frame: { origin: [705000, 5659000] as [number, number], headingDeg: 0 }, segments: [] as [[number, number], [number, number]][] };
async function setup() {
  n = 0;
  const store = createStore(new Sync({ transport: transport(), storage, clock, key: "t" }), "medium");
  await store.load();
  const deps = { store, mint, today: () => "2026-12-03", site };
  return { store, plant: createPlantController(deps), build: createBuildController(deps) };
}

test("a single plant is one add; undo leaves no plants", async () => {
  const { store, plant } = await setup();
  plant.pick("brandon_cedar");
  plant.single([705002, 5659003]);
  assert.equal(store.state.doc.plants.length, 1);
  assert.equal(store.state.doc.plants[0].species, "brandon_cedar");
  store.undo();
  assert.equal(store.state.doc.plants.length, 0);
});

test("a hedge along a 10 m line is one batch of plants at the species default spacing; one undo clears it", async () => {
  const { store, plant } = await setup();
  plant.pick("brandon_cedar");
  plant.setMode("hedge");
  const before = canonicalJson(store.state.doc);
  const count = plant.hedge([705000, 5659000], [705000, 5659010]);
  assert.equal(count, 14); // spacing 0.75 m (half the 1.5 m spread): floor(10 / 0.75) + 1
  assert.equal(store.state.doc.plants.length, count);
  store.undo();
  assert.equal(canonicalJson(store.state.doc), before);
  store.redo();
  assert.equal(store.state.doc.plants.length, count);
});

test("a hedge too dense for one action reports the reason and changes nothing", async () => {
  const { store, plant } = await setup();
  plant.pick("brandon_cedar");
  const v = store.state.version;
  assert.throws(() => plant.hedge([705000, 5659000], [705000, 5660000]), /At most 200/);
  assert.equal(store.state.version, v);
});

test("filling a planting bed plants inside it, all carrying the bed id", async () => {
  const { store, plant, build } = await setup();
  build.pick("planting");
  build.move([705005, 5659005], { alt: false });
  const bedId = build.place();
  plant.pick("hosta");
  const count = plant.fillBed(bedId);
  assert.ok(count > 0);
  assert.ok(store.state.doc.plants.every((p) => p.bed_id === bedId));
  store.undo();
  assert.equal(store.state.doc.plants.length, 0);
});
