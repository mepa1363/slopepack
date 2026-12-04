import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";
import * as copy from "../../src/yard/hud/copy.ts";
import { PassRefusal } from "../../src/yard/hud/make-it-real.ts";
import { codesFor, engineCamera, splitData, toBase64 } from "../../src/yard/render/passes-pure.ts";

const refusal = (message: string): RegExp => new RegExp(`${message.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`);
test("a refusal is a PassRefusal", () => {
  try { engineCamera(new THREE.OrthographicCamera(-1, 1, 1, -1)); assert.ok(false, "no throw"); } catch (e) { assert.ok(e instanceof PassRefusal); }
});

test("a three.js perspective camera becomes the engine camera in ENU metres", () => {
  const cam = new THREE.PerspectiveCamera(50, 2, 0.5, 800);
  cam.position.set(10, 5, -20); // east 10, up 5, north 20
  cam.lookAt(10, 5, -30); // looking north
  cam.updateMatrixWorld(true);
  assert.deepEqual(engineCamera(cam), {
    id: "yard:view", eye: [10, 20, 5], target: [10, 21, 5], up: [0, 0, 1], near_m: 0.5, far_m: 800,
    width_px: 1024, height_px: 768, projection: { type: "perspective", vertical_fov_deg: 50 },
  });
});

test("an orthographic camera is refused with the plain reason", () => {
  assert.throws(() => engineCamera(new THREE.OrthographicCamera(-1, 1, 1, -1)), refusal(copy.makeRealNeedsPerspective));
});

test("object codes are 1..n by sorted id, one per id", () => {
  assert.deepEqual(codesFor([{ id: "b", kind: "deck" }, { id: "a", kind: "fence" }, { id: "a", kind: "fence" }]),
    [{ id: "a", kind: "fence", code: 1 }, { id: "b", kind: "deck", code: 2 }]);
});

test("splitData reads bottom-first rows top-first and refuses an empty object pass", () => {
  // 2 x 2, rows bottom-first: [depth, code, 0, 1]
  const rgba = new Float32Array([1.5, 1, 0, 1, 2, 0, 0, 1, 3, 2, 0, 1, 4, 0, 0, 1]);
  const flipped = splitData(rgba, 2, 2, true);
  assert.deepEqual([...flipped.depth], [3, 4, 1.5, 2]);
  assert.deepEqual([...flipped.ids], [2, 0, 1, 0]);
  const straight = splitData(rgba, 2, 2, false);
  assert.deepEqual([...straight.depth], [1.5, 2, 3, 4]);
  const empty = new Float32Array([1, 0, 0, 1, 1, 0, 0, 1]);
  assert.throws(() => splitData(empty, 2, 1, false), refusal(copy.makeRealNoObjectsInView));
});

test("toBase64 encodes little-endian words", () => {
  assert.equal(toBase64(new Uint8Array(new Float32Array([1.5]).buffer)), "AADAPw==");
  assert.equal(toBase64(new Uint8Array(new Uint32Array([1]).buffer)), "AQAAAA==");
});
