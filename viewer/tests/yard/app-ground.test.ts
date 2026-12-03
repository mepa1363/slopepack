// APP-03: ctx.ground.pick: the pointer, the camera and the terrain give one ground point, in true data units.
import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { buildGroundMirror, pickGround } from "../../src/yard/interact/raycast.ts";
import { createWorld, setExaggeration } from "../../src/yard/render/exaggeration.ts";
import { createPicker } from "../../src/yard/app/ground.ts";
import { artifactPrefix, loadSite, SiteNotReady } from "../../src/yard/app/site.ts";
import { planeTerrain } from "./terrain.test.ts";

const ORIGIN = { e: 705000, n: 5659000 };
const RECT = { left: 0, top: 0, width: 200, height: 100 };

function rig(exaggeration = 1) {
  const world = createWorld();
  if (exaggeration !== 1) setExaggeration(world, exaggeration);
  const camera = new THREE.PerspectiveCamera(40, RECT.width / RECT.height, 0.1, 500);
  camera.position.set(3, 30, -7); // straight above east 3, north 7
  camera.up.set(0, 0, -1);
  camera.lookAt(3, 0, -7);
  camera.updateMatrixWorld(true);
  const pick = createPicker({ mirror: buildGroundMirror(planeTerrain()), pickGround, world, origin: ORIGIN, camera: () => camera, rect: () => RECT });
  return { pick };
}

test("the centre of the canvas picks east 705003, north 5659007, h 1.4 on the z = 0.2 y plane", () => {
  const p = rig().pick({ clientX: 100, clientY: 50 })!;
  assert.ok(p);
  assert.ok(Math.abs(p.east - 705003) < 1e-3 && Math.abs(p.north - 5659007) < 1e-3, JSON.stringify(p));
  assert.ok(Math.abs(p.h - 1.4) < 1e-3, String(p.h));
  assert.ok(Math.abs(p.x - 3) < 1e-3 && Math.abs(p.y - 7) < 1e-3);
});

test("height exaggeration changes what is drawn, not what is picked", () => {
  const p = rig(2).pick({ clientX: 100, clientY: 50 })!;
  assert.ok(Math.abs(p.h - 1.4) < 1e-3 && Math.abs(p.east - 705003) < 1e-3 && Math.abs(p.north - 5659007) < 1e-3, JSON.stringify(p));
});

test("a pointer whose ray misses the terrain picks nothing", () => {
  const p = rig().pick({ clientX: 100, clientY: 50 });
  assert.ok(p);
  const camera = new THREE.PerspectiveCamera(40, 2, 0.1, 500);
  camera.position.set(500, 30, -500);
  camera.up.set(0, 0, -1);
  camera.lookAt(500, 0, -500);
  camera.updateMatrixWorld(true);
  const far = createPicker({ mirror: buildGroundMirror(planeTerrain()), pickGround, world: createWorld(), origin: ORIGIN, camera: () => camera, rect: () => RECT });
  assert.equal(far({ clientX: 100, clientY: 50 }), null);
});

test("the artifact prefix follows the preview id", () => {
  assert.equal(artifactPrefix("p 1", undefined), "/projects/p%201/artifacts/");
  assert.equal(artifactPrefix("p", "abc"), "/projects/p/artifacts/abc/");
});

test("a project whose site model is not built yet is a typed error, not a blank scene", async () => {
  let error: unknown = null;
  try {
    await loadSite("p", async () => ({ ready: false }) as never, async () => new ArrayBuffer(0));
  } catch (e) { error = e; }
  assert.ok(error instanceof SiteNotReady);
});
