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
  await rig.setMode("plan", false);
  await rig.rotate(0.8, 0.5); // a drag in Plan must not tilt the camera
  rig.update(0);
  const planAfterRotate = state();
  await rig.setMode("walk", false);
  const before = rig.camera.position.x;
  rig.press("d");
  rig.update(1);
  const strafeRightDx = rig.camera.position.x - before;
  rig.press(null);
  const walk = state();
  rig.dispose();
  return { orbit, plan, planAfterRotate, strafeRightDx, walk, polar, groundAtCentre: ground(10, -15) };
}
