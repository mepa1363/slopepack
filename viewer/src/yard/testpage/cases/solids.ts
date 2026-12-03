// M3-06: the wall solid arrives from the worker only after the first wall commit. Until then the page shows
// a preview box. `window.__commitWall()` is the commit; the test page reports the phase and the solid's info.
import * as THREE from "three";
import { WallSolids } from "../../render/wall-solids";
import { getMaterial } from "../../render/materials/stylized";
import type { CaseContext, CaseResult } from "../main";

export function run({ canvas, adapter }: CaseContext): CaseResult {
  const scene = new THREE.Scene();
  const sun = new THREE.DirectionalLight(0xffffff, 1);
  sun.position.set(3, 4, 5);
  scene.add(sun, new THREE.AmbientLight(0xffffff, 0.5));
  const preview = new THREE.Mesh(new THREE.BoxGeometry(5, 1, 0.2).translate(2.5, 0.5, 0.1), new THREE.MeshBasicMaterial({ color: 0xaaaaff, transparent: true, opacity: 0.5 }));
  preview.name = "preview";
  scene.add(preview);
  const camera = new THREE.PerspectiveCamera(40, canvas.width / canvas.height, 0.1, 50);
  camera.position.set(0, 3, 9);
  camera.lookAt(0, 0, 0);
  const solids = new WallSolids();
  const out = (window as unknown as { __yardtest: Record<string, unknown> }).__yardtest;
  const state = { phase: "preview", started: false };
  adapter.render(scene, camera);
  Object.assign(out, state);
  (window as unknown as { __commitWall: () => Promise<void> }).__commitWall = async () => {
    const solid = await solids.wall(5, 0.2, 1.0);
    const mesh = new THREE.Mesh(solid.geometry, getMaterial("wall_face", "stylized"));
    mesh.name = "solid";
    mesh.rotation.x = -Math.PI / 2; // the solid is z-up; the scene is y-up
    scene.remove(preview);
    scene.add(mesh);
    adapter.render(scene, camera);
    Object.assign(out, { phase: "solid", started: solids.started, info: solid.info, meshes: scene.children.filter((c) => c.name).map((c) => c.name) });
  };
  return { phase: "preview", started: solids.started, meshes: scene.children.filter((c) => c.name).map((c) => c.name) };
}
