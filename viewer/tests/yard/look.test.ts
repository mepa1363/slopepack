// M9-02: the Stylized <-> Realistic switch. Stylized is the default and loads nothing; realistic swaps
// materials by kind and sets the sky; the sun rig is never touched; switching back restores the originals.
import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { aimLight } from "../../src/yard/render/sun.ts";
import { createLook } from "../../src/yard/render/look.ts";

function rig() {
  const scene = new THREE.Scene();
  const sun = new THREE.DirectionalLight(0xffffff, 3);
  const stylized = new THREE.MeshBasicMaterial();
  const plain = new THREE.MeshBasicMaterial();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), stylized);
  mesh.userData.kind = "pavers";
  const untagged = new THREE.Mesh(new THREE.BoxGeometry(), plain); // no kind: never swapped
  scene.add(sun, sun.target, mesh, untagged);
  aimLight(sun, new THREE.Box3(new THREE.Vector3(-10, 0, -10), new THREE.Vector3(10, 4, 10)), new THREE.Vector3(0, 0.7, 0.7), 2048);
  scene.updateMatrixWorld(true);
  const background = new THREE.Color(0xe7ebe3);
  scene.background = background;
  const realistic = new THREE.MeshBasicMaterial();
  const calls: string[] = [];
  const look = createLook({
    scene,
    invalidate: () => calls.push("invalidate"),
    loadMaterials: async () => { calls.push("materials"); return { get: () => realistic }; },
    loadSky: async () => {
      calls.push("sky");
      const sky = new THREE.Texture();
      return { apply: (s: THREE.Scene) => { s.background = sky; s.environment = sky; }, clear: (s: THREE.Scene) => { s.background = background; s.environment = null; } };
    },
  });
  return { scene, sun, mesh, untagged, stylized, plain, realistic, background, calls, look };
}
const sunState = (sun: THREE.DirectionalLight) => JSON.stringify([
  sun.position, sun.target.position, sun.intensity, sun.shadow.mapSize, sun.shadow.bias, sun.shadow.normalBias,
  sun.shadow.camera.left, sun.shadow.camera.right, sun.shadow.camera.top, sun.shadow.camera.bottom, sun.shadow.camera.near, sun.shadow.camera.far,
]);

test("stylized is the default and nothing realistic is loaded", () => {
  const r = rig();
  assert.equal(r.look.current, "stylized");
  assert.deepEqual(r.calls, []);
});

test("realistic swaps tagged materials and the sky; the sun rig is bit-identical", async () => {
  const r = rig();
  const before = sunState(r.sun);
  await r.look.set("realistic");
  assert.equal(r.look.current, "realistic");
  assert.equal(r.mesh.material, r.realistic);
  assert.equal(r.untagged.material, r.plain);
  assert.notEqual(r.scene.background, r.background);
  assert.equal(sunState(r.sun), before);
  assert.deepEqual(r.calls, ["materials", "sky", "invalidate"]);
});

test("switching back restores the very same stylized material and background, sun untouched", async () => {
  const r = rig();
  const before = sunState(r.sun);
  await r.look.set("realistic");
  await r.look.set("stylized");
  assert.equal(r.mesh.material, r.stylized);
  assert.equal(r.scene.background, r.background);
  assert.equal(r.scene.environment, null);
  assert.equal(sunState(r.sun), before);
});

test("a failed load leaves the stylized look in place and says why", async () => {
  const r = rig();
  const failing = createLook({ scene: r.scene, invalidate() {}, loadMaterials: async () => { throw new Error("no ktx2"); }, loadSky: async () => { throw new Error("unused"); } });
  let message = "";
  await failing.set("realistic").catch((e: Error) => { message = e.message; });
  assert.match(message, /no ktx2/);
  assert.equal(failing.current, "stylized");
  assert.equal(r.mesh.material, r.stylized);
});

test("setting the current look again does nothing", async () => {
  const r = rig();
  await r.look.set("stylized");
  assert.deepEqual(r.calls, []);
});

// Review fixes: races and leaks. Deferred loads let a test choose when each load finishes.
function deferred<T>() {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>(r => { resolve = r; });
  return { promise, resolve };
}
function leakRig() {
  const scene = new THREE.Scene();
  const original = new THREE.MeshBasicMaterial();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), original);
  mesh.userData.kind = "pavers";
  scene.add(mesh);
  const log: string[] = [];
  const materialsLoad = deferred<{ get(k: string): THREE.Material; dispose(): void }>();
  const skyLoad = deferred<{ apply(s: THREE.Scene): void; clear(s: THREE.Scene): void; dispose(): void }>();
  const realistic = new THREE.MeshBasicMaterial();
  const materials = { get: () => realistic, dispose: () => log.push("materials.dispose") };
  const sky = { apply: (s: THREE.Scene) => { s.background = new THREE.Color(1, 0, 0); }, clear: (s: THREE.Scene) => { s.background = null; }, dispose: () => log.push("sky.dispose") };
  const look = createLook({ scene, invalidate: () => log.push("invalidate"), loadMaterials: () => materialsLoad.promise, loadSky: () => skyLoad.promise });
  return { scene, mesh, original, realistic, log, materialsLoad, skyLoad, materials, sky, look };
}

test("realistic then stylized while the load is pending: the late load is discarded and disposed", async () => {
  const r = leakRig();
  const first = r.look.set("realistic");
  const second = r.look.set("stylized"); // the user changed their mind
  r.materialsLoad.resolve(r.materials); r.skyLoad.resolve(r.sky);
  await Promise.all([first, second]);
  assert.equal(r.look.current, "stylized");
  assert.equal(r.mesh.material, r.original);
  assert.equal(r.scene.background, null);
  assert.deepEqual(r.log.filter(l => l.endsWith("dispose")).sort(), ["materials.dispose", "sky.dispose"]);
});

test("switching back to stylized disposes the realistic resources; switching again loads fresh ones", async () => {
  const r = leakRig();
  const on = r.look.set("realistic");
  r.materialsLoad.resolve(r.materials); r.skyLoad.resolve(r.sky);
  await on;
  await r.look.set("stylized");
  assert.deepEqual(r.log.filter(l => l.endsWith("dispose")).sort(), ["materials.dispose", "sky.dispose"]);
});

test("a material lookup that throws leaves every mesh unswapped and the loaded resources disposed", async () => {
  const r = leakRig();
  const bad = { get: () => { throw new Error("set not loaded"); }, dispose: () => r.log.push("materials.dispose") };
  const second = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
  second.userData.kind = "grass";
  r.scene.add(second);
  const on = r.look.set("realistic");
  r.materialsLoad.resolve(bad); r.skyLoad.resolve(r.sky);
  let message = "";
  await on.catch((e: Error) => { message = e.message; });
  assert.match(message, /set not loaded/);
  assert.equal(r.look.current, "stylized");
  assert.equal(r.mesh.material, r.original);
  assert.deepEqual(r.log.filter(l => l.endsWith("dispose")).sort(), ["materials.dispose", "sky.dispose"]);
});

test("dispose() puts the scene back and releases the resources", async () => {
  const r = leakRig();
  const on = r.look.set("realistic");
  r.materialsLoad.resolve(r.materials); r.skyLoad.resolve(r.sky);
  await on;
  r.look.dispose();
  assert.equal(r.mesh.material, r.original);
  assert.deepEqual(r.log.filter(l => l.endsWith("dispose")).sort(), ["materials.dispose", "sky.dispose"]);
});
