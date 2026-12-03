// SURF-light: the look toggle through the Light controller. The look swaps materials and the sky; the sun rig
// (and so the shadow study) is bit-identical in both looks and at the same tier. Low tier never loads post.
import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { Sync, type Clock, type ServerDesign, type Transport } from "../../src/yard/engine/sync.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { createStore } from "../../src/yard/app/store.ts";
import { createLightController } from "../../src/yard/app/surfaces/light/controller.ts";
import { postNodes } from "../../src/yard/render/post-plan.ts";

const clock: Clock = { setTimeout: () => 1, clearTimeout: () => {} };
const storage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const transport = (): Transport => ({
  get: async (): Promise<ServerDesign> => ({ revision: 0, base: emptyDoc({ A: "Patio" }), log: [], cursor: 0 }),
  post: async (b) => ({ revision: 1, cursor: b.ops.length, engine_values: {} }),
});
const calgary = { latitude: 51.0447, longitude: -114.0719 };

async function setup(tier: "low" | "medium" = "medium", fail = false) {
  const store = createStore(new Sync({ transport: transport(), storage, clock, key: "t" }), tier);
  await store.load();
  const scene = new THREE.Scene();
  const root = new THREE.Group();
  scene.add(root);
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(4, 2, 4), new THREE.MeshBasicMaterial());
  mesh.userData.kind = "pavers";
  root.add(mesh);
  const loaded: string[] = [];
  let invalidated = 0;
  const realistic = new THREE.MeshBasicMaterial();
  const controller = createLightController({
    host: { root, invalidate: () => { invalidated++; } },
    store,
    scene,
    place: calgary,
    loadMaterials: async () => { loaded.push("materials"); if (fail) throw new Error("no ktx2"); return { get: () => realistic }; },
    loadSky: async () => { loaded.push("sky"); return { apply() {}, clear() {} }; },
  });
  return { store, controller, loaded, mesh, realistic, invalidated: () => invalidated };
}

test("the look is stylized at the start and nothing realistic is loaded", async () => {
  const s = await setup();
  assert.equal(s.store.state.look, "stylized");
  assert.deepEqual(s.loaded, []);
});

test("the sun rig is identical before, in and after the realistic look", async () => {
  const s = await setup();
  s.controller.setTime("2026-09-21", 15 * 60);
  const before = JSON.stringify(s.controller.rigSnapshot());
  await s.controller.setLook("realistic");
  assert.equal(s.store.state.look, "realistic");
  assert.equal(s.mesh.material, s.realistic);
  assert.equal(JSON.stringify(s.controller.rigSnapshot()), before);
  await s.controller.setLook("stylized");
  assert.equal(s.store.state.look, "stylized");
  assert.equal(JSON.stringify(s.controller.rigSnapshot()), before);
});

test("a failed load leaves the stylized look and rejects, so the toggle can say so", async () => {
  const s = await setup("medium", true);
  await assert.rejects(s.controller.setLook("realistic"), /no ktx2/);
  assert.equal(s.store.state.look, "stylized");
});

test("setTime moves the light and asks for a frame; the reading is the TimeBar's", async () => {
  const s = await setup();
  const before = s.invalidated();
  s.controller.setTime("2026-06-21", 13 * 60 + 30);
  assert.ok(s.invalidated() > before);
  const reading = s.controller.reading();
  assert.ok(reading && reading.up && reading.altitudeDeg > 61.5 && reading.altitudeDeg < 63);
});

test("the shadow map follows the tier, and the low tier's post list holds neither TRAA nor SSR in either look", async () => {
  const low = await setup("low");
  const med = await setup("medium");
  assert.equal((low.controller.rigSnapshot() as { mapSize: number[] }).mapSize[0], 1024);
  assert.equal((med.controller.rigSnapshot() as { mapSize: number[] }).mapSize[0], 2048);
  for (const look of ["stylized", "realistic"] as const) {
    const nodes = postNodes(look, "low");
    assert.ok(!nodes.includes("traa") && !nodes.includes("ssr"));
  }
});

test("without a known place the reading is absent and the controller says why", async () => {
  const store = createStore(new Sync({ transport: transport(), storage, clock, key: "t" }), "medium");
  await store.load();
  const root = new THREE.Group();
  const c = createLightController({ host: { root, invalidate() {} }, store, scene: new THREE.Scene(), place: { reason: "x" }, loadMaterials: async () => ({ get: () => new THREE.MeshBasicMaterial() }), loadSky: async () => ({ apply() {}, clear() {} }) });
  c.setTime("2026-06-21", 13 * 60);
  assert.equal(c.reading(), null);
  assert.equal(c.placeKnown(), false);
});
