// Build and Plant in a second option (SURF-build follow-up, #337). Run with: node --test tests/yard/surface-options.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { Sync, type Transport, type Clock, type ServerDesign } from "../../src/yard/engine/sync.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { createStore } from "../../src/yard/app/store.ts";
import { createOptionOp } from "../../src/yard/hud/options-model.ts";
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
  const { slot, op } = createOptionOp(store.state.doc, { op_id: mint(), origin: "hand", at: "2026-12-03" });
  store.dispatch(op);
  return { store, slot, build: createBuildController(deps), plant: createPlantController(deps) };
}

test("with option B active, objects and plants carry option B and A is untouched", async () => {
  const { store, slot, build, plant } = await setup();
  assert.equal(slot, "B");
  build.pick("deck");
  build.move([705002, 5659002], { alt: false });
  const deckA = build.place(); // active is still A
  store.setActive("B");
  build.pick("pergola");
  build.move([705010, 5659010], { alt: false });
  const pergolaB = build.place();
  plant.pick("brandon_cedar");
  plant.hedge([705000, 5659020], [705000, 5659024]);
  const opt = (id: string) => store.state.doc.objects.find((o) => o.id === id)!.option;
  assert.equal(opt(deckA), "A");
  assert.equal(opt(pergolaB), "B");
  assert.ok(store.state.doc.plants.length > 0 && store.state.doc.plants.every((p) => p.option === "B"));
});

test("one undo takes the hedge out of B and leaves the deck in A", async () => {
  const { store, build, plant } = await setup();
  build.pick("deck");
  build.move([705002, 5659002], { alt: false });
  const deckA = build.place();
  store.setActive("B");
  plant.pick("brandon_cedar");
  plant.hedge([705000, 5659020], [705000, 5659024]);
  store.undo();
  assert.equal(store.state.doc.plants.length, 0);
  assert.equal(store.state.doc.objects.some((o) => o.id === deckA), true);
});
