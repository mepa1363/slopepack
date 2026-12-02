// Drives CameraRig through orbit -> plan -> walk and reports where the camera ends up.
import * as THREE from "three";
import type { CaseContext, CaseResult } from "../main";

export async function run({ canvas, adapter }: CaseContext): Promise<CaseResult> {
  const { CameraRig } = await import("../../interact/rig");
  const box = { minX: 0, maxX: 20, minZ: -30, maxZ: 0 };
  const ground = (x: number, z: number): number => 0.2 * -z + 0.1 * x; // z = 0.2·north + 0.1·east
  const rig = new CameraRig({ canvas, box, groundAt: ground });
  const scene = new THREE.Scene();
  scene.add(new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ color: 0x336699 })));
  const state = (): Record<string, unknown> => {
    adapter.render(scene, rig.camera);
    const p = rig.camera.position;
    return { mode: rig.mode, ortho: rig.camera instanceof THREE.OrthographicCamera, position: [p.x, p.y, p.z] };
  };
  await rig.setMode("orbit", false);
  const orbit = state();
  const polar = rig.polar();
  await rig.setMode("plan", false);
  const plan = state();
  await rig.setMode("walk", false);
  rig.update(0.016);
  const walk = state();
  rig.dispose();
  return { orbit, plan, walk, polar, groundAtCentre: ground(10, -15) };
}
