// Renders a fixture with one selected box and reports the mask, the outline ring and the GTAO-free
// final view as pixel arrays, so the test can compare the GPU outline with the CPU dilation.
import * as THREE from "three";
import type { CaseContext, CaseResult } from "../main";
import { createPost, SELECTION_LAYER } from "../../render/post";
import type { Tier } from "../../render/tiers";

function read(canvas: HTMLCanvasElement): Uint8ClampedArray {
  const copy = document.createElement("canvas");
  copy.width = canvas.width; copy.height = canvas.height;
  const context = copy.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(canvas, 0, 0);
  return context.getImageData(0, 0, canvas.width, canvas.height).data;
}

export async function run({ canvas, adapter, search }: CaseContext): Promise<CaseResult> {
  const tier = (search.get("tier") ?? "medium") as Tier;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xe7ebe3); // a light background must not leak into the mask
  adapter.renderer.setClearColor(0xe7ebe3, 1);
  const unlit = (c: number) => new THREE.MeshBasicMaterial({ color: c });
  const selected = new THREE.Mesh(new THREE.BoxGeometry(2, 1, 2), unlit(0xe3a13a));
  selected.layers.enable(SELECTION_LAYER);
  const other = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), unlit(0x2f5d45));
  other.position.set(3.5, 0.5, 0);
  scene.add(selected, other);
  const camera = new THREE.PerspectiveCamera(40, canvas.width / canvas.height, 0.1, 50);
  camera.position.set(2, 6, 9);
  camera.lookAt(1.5, 0, 0);
  camera.updateMatrixWorld(true);
  const post = createPost(adapter.renderer, scene, camera, tier);
  camera.position.set(3, 5.5, 8.5); // move after createPost: the pass must follow the real camera
  camera.lookAt(1.2, 0, 0);
  camera.updateMatrixWorld(true);
  const frame = (view: "mask" | "outline" | "final"): number[] => {
    post.setView(view);
    post.render();
    const data = read(canvas);
    const out: number[] = [];
    for (let i = 0; i < data.length; i += 4) out.push(data[i]);
    return out;
  };
  const mask = frame("mask"), outline = frame("outline"), final = frame("final");
  return { width: canvas.width, height: canvas.height, mask, outline, final, tier };
}
