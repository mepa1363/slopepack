// Render-only height exaggeration (UI guide §3.4, D3). All scene content lives under one "world"
// Group whose up axis is scaled; lights, the camera and the HUD stay outside it. Data, numbers and
// checks never see the factor, and picks divide it back out (pickWorld).
import * as THREE from "three";
import { EXAGGERATIONS } from "../scene/section.ts";
import { pickGround } from "../interact/raycast.ts";
import type { GroundHit, GroundMirror } from "../interact/raycast.ts";

type V3 = { x: number; y: number; z: number };

export function createWorld(): THREE.Group {
  const world = new THREE.Group();
  world.name = "yard-world";
  return world;
}

/** Scale the world's up axis about the pack origin (height 0). Only 1, 1.5 and 2 exist. */
export function setExaggeration(world: THREE.Group, factor: number): void {
  if (!(EXAGGERATIONS as readonly number[]).includes(factor)) throw new Error("exaggeration must be 1, 1.5 or 2");
  world.scale.set(1, factor, 1);
  world.updateMatrixWorld(true);
}

/** Move a ray from drawn space back into data space: heights are divided by the world's scale. */
export function toDataRay(world: THREE.Group, origin: V3, direction: V3): { origin: V3; direction: V3 } {
  const k = world.scale.y;
  return { origin: { x: origin.x, y: origin.y / k, z: origin.z }, direction: { x: direction.x, y: direction.y / k, z: direction.z } };
}

/** Pick the ground under a ray given in drawn (exaggerated) space; the hit is in true data units. */
export function pickWorld(mirror: GroundMirror, world: THREE.Group, origin: V3, direction: V3): GroundHit | null {
  const r = toDataRay(world, origin, direction);
  return pickGround(mirror, r.origin, r.direction);
}
