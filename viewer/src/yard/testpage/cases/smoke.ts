// Draws one frame with a lit box and reports the centre pixel, to prove the page runs end to end.
import * as THREE from "three";
import type { CaseContext, CaseResult } from "../main";

export function run({ canvas, adapter }: CaseContext): CaseResult {
  const scene = new THREE.Scene();
  scene.add(new THREE.AmbientLight(0xffffff, 3));
  scene.add(new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), new THREE.MeshBasicMaterial({ color: 0x00aa00 })));
  const camera = new THREE.PerspectiveCamera(40, canvas.width / canvas.height, 0.1, 50);
  camera.position.set(0, 0, 8);
  adapter.render(scene, camera);
  // Read in the same task as the draw, so the drawing buffer is still valid.
  const copy = document.createElement("canvas");
  copy.width = canvas.width; copy.height = canvas.height;
  const context = copy.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(canvas, 0, 0);
  const [r, g, b] = context.getImageData(canvas.width >> 1, canvas.height >> 1, 1, 1).data;
  return { centre: [r, g, b] };
}
