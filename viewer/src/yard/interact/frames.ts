// Camera framing maths for the three modes (spec §8.5). Pure: no controls, no DOM, so the
// numbers are unit-tested. Axes: x east, y up, z = -north.
import * as THREE from "three";

export interface Box2 { minX: number; maxX: number; minZ: number; maxZ: number }

export const WALK_EYE_M = 1.6;
/** Keeps the orbit camera above the ground plane through the target. */
export const MAX_POLAR = Math.PI / 2 - 0.05;
export const MIN_POLAR = 0.05;
export const TRANSITION_MS = 400;

export const clampPolar = (polar: number): number => Math.min(MAX_POLAR, Math.max(MIN_POLAR, polar));

export interface PlanFrame { centreX: number; centreZ: number; halfWidth: number; halfHeight: number }

/** Orthographic half-extents that fit the box on a canvas with `margin` (a share of each side) free. */
export function planFrame(box: Box2, width: number, height: number, margin = 0.05): PlanFrame {
  const bw = box.maxX - box.minX, bh = box.maxZ - box.minZ;
  const pxPerM = Math.min((width * (1 - 2 * margin)) / bw, (height * (1 - 2 * margin)) / bh);
  return {
    centreX: (box.minX + box.maxX) / 2, centreZ: (box.minZ + box.maxZ) / 2,
    halfWidth: width / 2 / pxPerM, halfHeight: height / 2 / pxPerM,
  };
}

/** A top-down orthographic camera, north up, `height` metres above y = 0. */
export function planCamera(frame: PlanFrame, height: number): THREE.OrthographicCamera {
  const camera = new THREE.OrthographicCamera(-frame.halfWidth, frame.halfWidth, frame.halfHeight, -frame.halfHeight, 0.1, height * 4);
  camera.up.set(0, 0, -1);
  camera.position.set(frame.centreX, height, frame.centreZ);
  camera.lookAt(frame.centreX, 0, frame.centreZ);
  camera.updateMatrixWorld(true);
  camera.updateProjectionMatrix();
  return camera;
}

/** The default dollhouse view: from the south-east, above, looking at the box centre. */
export function orbitStart(box: Box2, groundY: number): { position: THREE.Vector3; target: THREE.Vector3 } {
  const target = new THREE.Vector3((box.minX + box.maxX) / 2, groundY, (box.minZ + box.maxZ) / 2);
  const reach = Math.hypot(box.maxX - box.minX, box.maxZ - box.minZ);
  return { target, position: target.clone().add(new THREE.Vector3(0.55, 0.7, 0.45).normalize().multiplyScalar(reach * 1.1)) };
}

export const walkEye = (x: number, z: number, groundY: number): THREE.Vector3 => new THREE.Vector3(x, groundY + WALK_EYE_M, z);
