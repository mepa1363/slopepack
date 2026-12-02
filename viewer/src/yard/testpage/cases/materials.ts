// A sphere in the stylized lawn material under one directional light: the diffuse is banded, so the
// lit disc has at most 3 distinct colours (UI guide §3.1) and no specular highlight.
import * as THREE from "three";
import { getMaterial } from "../../render/materials/stylized";
import type { CaseContext, CaseResult } from "../main";

export function run({ canvas, adapter }: CaseContext): CaseResult {
  const scene = new THREE.Scene();
  const sun = new THREE.DirectionalLight(0xffffff, 1);
  sun.position.set(3, 4, 5);
  scene.add(sun);
  scene.add(new THREE.Mesh(new THREE.SphereGeometry(2, 64, 48), getMaterial("lawn_gentle", "stylized")));
  const camera = new THREE.PerspectiveCamera(40, canvas.width / canvas.height, 0.1, 50);
  camera.position.set(0, 0, 9);
  adapter.renderer.setClearColor(0xff00ff);
  adapter.render(scene, camera);
  const copy = document.createElement("canvas");
  copy.width = canvas.width; copy.height = canvas.height;
  const context = copy.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(canvas, 0, 0);
  const data = context.getImageData(0, 0, canvas.width, canvas.height).data;
  const colours = new Set<string>();
  for (let i = 0; i < data.length; i += 4) {
    if (data[i] === 255 && data[i + 1] === 0 && data[i + 2] === 255) continue; // clear colour
    colours.add(`${data[i]},${data[i + 1]},${data[i + 2]}`);
  }
  let brightest = [0, 0, 0];
  for (const c of colours) { const v = c.split(",").map(Number); if (v[0] + v[1] + v[2] > brightest[0] + brightest[1] + brightest[2]) brightest = v; }
  return { distinctColours: colours.size, colours: [...colours].slice(0, 12), brightest };
}
