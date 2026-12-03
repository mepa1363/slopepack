// The ink outline pass on a fixture with smooth shapes only (two spheres on a ground plane), so every
// edge is also an object-ID edge. Reports the ID buffer, the ink coverage and the final image, and a
// second final render with a still camera for the byte-identical check.
import * as THREE from "three";
import type { CaseContext, CaseResult } from "../main";
import { createPost } from "../../render/post";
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
  scene.background = new THREE.Color(0xd5e8e6);
  adapter.renderer.setClearColor(0xd5e8e6, 1);
  const sun = new THREE.DirectionalLight(0xffffff, 1.2);
  sun.position.set(4, 8, 5);
  scene.add(sun, new THREE.AmbientLight(0xffffff, 0.5));
  const material = (c: number) => new THREE.MeshLambertMaterial({ color: c });
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(30, 30, 1, 1).rotateX(-Math.PI / 2), material(0xaed487));
  const a = new THREE.Mesh(new THREE.SphereGeometry(1.5, 48, 32), material(0xdcccb4));
  a.position.set(-2, 1.5, 0);
  const b = new THREE.Mesh(new THREE.SphereGeometry(1, 48, 32), material(0x6f8594));
  b.position.set(2.2, 1, 0.5);
  if (search.get("what") === "depth") {
    // Two parallel quads of one colour, both built in world coordinates (same origin, same material colour):
    // they share an object ID and a normal, so only the depth step marks the front quad's edge.
    scene.clear();
    scene.add(sun, new THREE.AmbientLight(0xffffff, 0.5));
    const quad = (x: number, z: number) => new THREE.Mesh(new THREE.PlaneGeometry(6, 5).translate(x, 2.5, z), material(0xaed487));
    scene.add(quad(-1, 0), quad(2, -4));
  } else scene.add(ground, a, b);
  const camera = new THREE.PerspectiveCamera(40, canvas.width / canvas.height, 0.1, 80);
  camera.position.set(0, 4, 11);
  camera.lookAt(0, 1, 0);
  camera.updateMatrixWorld(true);
  const post = createPost(adapter.renderer, scene, camera, tier, { ink: true, dpr: 1, wobble: search.get("wobble") !== "0" });
  const channel = (view: "id" | "ink" | "final"): { r: number[]; g: number[]; b: number[] } => {
    post.setView(view);
    post.render();
    const data = read(canvas);
    const r: number[] = [], g: number[] = [], b: number[] = [];
    for (let i = 0; i < data.length; i += 4) { r.push(data[i]!); g.push(data[i + 1]!); b.push(data[i + 2]!); }
    return { r, g, b };
  };
  const id = channel("id").r, ink = channel("ink").r;
  const first = channel("final"), second = channel("final");
  let identical = true;
  for (let i = 0; i < first.r.length; i++) if (first.r[i] !== second.r[i] || first.g[i] !== second.g[i] || first.b[i] !== second.b[i]) { identical = false; break; }
  return { width: canvas.width, height: canvas.height, id, ink, final: first.r, identical, tier };
}
