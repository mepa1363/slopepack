import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";
import { clampPolar, orbitStart, planCamera, planFrame, walkEye, WALK_EYE_M } from "../../src/yard/interact/frames.ts";

// A 20 m (east) x 30 m (north) parcel, three.js axes: x east, z = -north.
const BOX = { minX: 0, maxX: 20, minZ: -30, maxZ: 0 };

const pixel = (camera: THREE.Camera, x: number, z: number, w: number, h: number): [number, number] => {
  const v = new THREE.Vector3(x, 0, z).project(camera);
  return [((v.x + 1) / 2) * w, ((1 - v.y) / 2) * h];
};

for (const [w, h] of [[1280, 800], [390, 844]] as const) {
  test(`plan mode ${w}x${h}: bbox corners land where a 5 % margin puts them, within 1 px`, () => {
    const camera = planCamera(planFrame(BOX, w, h, 0.05), 100);
    const scale = Math.min((w * 0.9) / 20, (h * 0.9) / 30); // px per m, margin on each side
    const [cx, cy] = [w / 2, h / 2];
    const want = (east: number, north: number): [number, number] =>
      [cx + (east - 10) * scale, cy - (north - 15) * scale];
    // north is up on screen: z = -north
    for (const [x, z] of [[0, 0], [20, 0], [0, -30], [20, -30]] as const) {
      const [px, py] = pixel(camera, x, z, w, h);
      const [ex, ey] = want(x, -z);
      assert.ok(Math.abs(px - ex) <= 1 && Math.abs(py - ey) <= 1, `${x},${z}: ${px},${py} vs ${ex},${ey}`);
    }
  });
}

test("plan mode keeps the whole box inside the canvas with at least the margin on the tight axis", () => {
  const camera = planCamera(planFrame(BOX, 390, 844, 0.05), 100);
  const [left] = pixel(camera, 0, -15, 390, 844);
  assert.ok(left >= 390 * 0.05 - 1);
});

test("orbit: the polar angle is clamped so the camera never goes below the ground", () => {
  assert.ok(clampPolar(Math.PI) < Math.PI / 2);
  assert.equal(clampPolar(0.2), 0.2);
  assert.ok(clampPolar(-1) > 0);
});

test("orbit start looks at the parcel centre from the south-east and above", () => {
  const { position, target } = orbitStart(BOX, 0);
  assert.deepEqual([target.x, target.z], [10, -15]);
  assert.ok(position.y > target.y && position.x > target.x && position.z > target.z);
});

test("walk: the eye is 1.6 m above the design ground", () => {
  assert.equal(WALK_EYE_M, 1.6);
  assert.equal(walkEye(5, 7, 2.25).y, 2.25 + 1.6);
});
