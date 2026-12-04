// SURF-light: the look toggle through the Light controller. The look swaps materials and the sky; it never
// calls `setSun` and never touches the scene's light, so the shadow study is the same in both looks.
// The low tier's post list holds neither TRAA nor SSR in either look.
import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { Sync, type Clock, type ServerDesign, type Transport } from "../../src/yard/engine/sync.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { createStore } from "../../src/yard/app/store.ts";
import { createLightController } from "../../src/yard/app/surfaces/light/controller.ts";
import { postNodes } from "../../src/yard/render/post-plan.ts";
import { sunDirection, localToUtc } from "../../src/yard/render/sun.ts";

const clock: Clock = { setTimeout: () => 1, clearTimeout: () => {} };
const storage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const transport = (): Transport => ({
  get: async (): Promise<ServerDesign> => ({ revision: 0, base: emptyDoc({ A: "Patio" }), log: [], cursor: 0 }),
  post: async (b) => ({ revision: 1, cursor: b.ops.length, engine_values: {} }),
});

async function setup(fail = false) {
  const store = createStore(new Sync({ transport: transport(), storage, clock, key: "t" }), "medium");
  await store.load();
  const scene = new THREE.Scene();
  const root = new THREE.Group();
  const light = new THREE.DirectionalLight(0xffffff, 1.4);
  scene.add(root, light, light.target);
  light.position.set(1, 2, 3);
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(4, 2, 4), new THREE.MeshBasicMaterial());
  mesh.userData.kind = "pavers";
  root.add(mesh);
  const sunCalls: string[] = [];
  const realistic = new THREE.MeshBasicMaterial();
  const host = { root, invalidate() {}, setCameraEnabled(_on: boolean) {} };
  const controller = createLightController({
    host,
    store,
    scene,
    setSun: (iso, minutes) => { sunCalls.push(`${iso} ${minutes}`); return sunDirection(localToUtc(iso, Math.floor(minutes / 60), minutes % 60), 51.0447, -114.0719); },
    loadMaterials: async () => { if (fail) throw new Error("no ktx2"); return { get: () => realistic }; },
    loadSky: async () => ({ apply() {}, clear() {} }),
  });
  return { store, controller, mesh, realistic, light, sunCalls, host, root };
}
const lightState = (l: THREE.DirectionalLight): string => JSON.stringify([l.position, l.target.position, l.intensity, l.shadow.mapSize, l.shadow.bias]);

test("the look is stylized at the start", async () => {
  const s = await setup();
  assert.equal(s.store.state.look, "stylized");
});

test("the realistic look never calls setSun and leaves the light untouched, both ways", async () => {
  const s = await setup();
  s.controller.setTime("2026-09-21", 15 * 60);
  const calls = s.sunCalls.length;
  const before = lightState(s.light);
  await s.controller.setLook("realistic");
  assert.equal(s.store.state.look, "realistic");
  assert.equal(s.mesh.material, s.realistic);
  await s.controller.setLook("stylized");
  assert.equal(s.store.state.look, "stylized");
  assert.equal(s.sunCalls.length, calls);
  assert.equal(lightState(s.light), before);
});

test("a failed load leaves the stylized look and rejects, so the toggle can say so", async () => {
  const s = await setup(true);
  await assert.rejects(s.controller.setLook("realistic"), /no ktx2/);
  assert.equal(s.store.state.look, "stylized");
});

test("without a renderer the default loaders fail with a reason and the look stays stylized", async () => {
  const store = createStore(new Sync({ transport: transport(), storage, clock, key: "t" }), "medium");
  await store.load();
  const scene = new THREE.Scene();
  const root = new THREE.Group();
  scene.add(root);
  const c = createLightController({ host: { root, invalidate() {}, setCameraEnabled() {} }, store, scene, setSun: () => null });
  await assert.rejects(c.setLook("realistic"), /needs the renderer/);
  assert.equal(store.state.look, "stylized");
});

test("a mesh rebuilt while the realistic look is on keeps the realistic material", async () => {
  const s = await setup();
  await s.controller.setLook("realistic");
  const stylized = new THREE.MeshBasicMaterial();
  const rebuilt = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), stylized);
  rebuilt.userData.kind = "pavers";
  s.root.add(rebuilt);
  s.host.invalidate(); // a layer rebuild asks for a frame after it adds the new mesh
  assert.equal(rebuilt.material, s.realistic);
  assert.equal(s.mesh.material, s.realistic);
});

test("the low tier's post list holds neither TRAA nor SSR in either look", () => {
  for (const look of ["stylized", "realistic"] as const) {
    const nodes = postNodes(look, "low");
    assert.ok(!nodes.includes("traa") && !nodes.includes("ssr"), look);
  }
});
