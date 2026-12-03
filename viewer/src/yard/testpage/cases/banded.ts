// Studio's scene is built from plain Lambert materials (massing, objects) and the GPU terrain; the
// banding pass turns them into 3-band toon materials. `what=sphere`: a Lambert sphere after upgradeLegacy.
// `what=terrain`: a sloping terrain under one light. Counts the distinct lit colours (<= 3 bands).
import * as THREE from "three";
import type { Terrain } from "../../../pack";
import { MeshLambertNodeMaterial } from "three/webgpu";
import { buildGpuTerrain } from "../../render/terrain";
import { upgradeLegacy } from "../../render/legacy";
import type { CaseContext, CaseResult } from "../main";

function plane(n: number, cell: number): Terrain {
  const z = new Float32Array(n * n), status = new Uint8Array(n * n).fill(1), zeros = new Float32Array(n * n);
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) z[r * n + c] = 2.0 * Math.cos((Math.PI * r * cell) / 5) + 1.0 * Math.cos((Math.PI * c * cell) / 4); // curved: many normals
  return { width: n, height: n, cell, x0: 0, y0: 10, z, status, deriveStatus: status.slice(), flowStatus: status.slice(),
    slope: new Float32Array(n * n).fill(8), aspect: zeros, flowDir: zeros, flowAcc: zeros };
}

export function run({ canvas, adapter, search }: CaseContext): CaseResult {
  const what = search.get("what") ?? "sphere";
  const scene = new THREE.Scene();
  const sun = new THREE.DirectionalLight(0xffffff, 1.4);
  scene.add(sun);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x555560, 1.1)); // Studio's own fill light (scene.ts)
  let camera: THREE.Camera;
  if (what === "sphere") {
    sun.position.set(3, 4, 5);
    scene.add(new THREE.Mesh(new THREE.SphereGeometry(2, 64, 48), new THREE.MeshLambertMaterial({ color: 0x97c173 })));
    camera = new THREE.PerspectiveCamera(40, canvas.width / canvas.height, 0.1, 50);
    camera.position.set(0, 0, 9);
  } else {
    sun.position.set(-8, 5, 3);
    const terrain = buildGpuTerrain(plane(51, 0.2), 256);
    if (search.get("lambert") === "1") { // the same terrain, smooth: the control that proves the test can tell
      const m = terrain.mesh.material as unknown as { colorNode: unknown; emissiveNode: unknown; positionNode: unknown };
      const smooth = new MeshLambertNodeMaterial({ vertexColors: true, side: THREE.DoubleSide });
      Object.assign(smooth, { colorNode: m.colorNode, emissiveNode: m.emissiveNode, positionNode: m.positionNode });
      terrain.mesh.material = smooth;
    }
    scene.add(terrain.mesh);
    camera = new THREE.PerspectiveCamera(40, canvas.width / canvas.height, 0.1, 100);
    camera.position.set(5, 12, 8);
    camera.lookAt(5, 0, -5);
  }
  upgradeLegacy(scene);
  adapter.renderer.setClearColor(0xff00ff);
  adapter.render(scene, camera);
  const copy = document.createElement("canvas");
  copy.width = canvas.width; copy.height = canvas.height;
  const context = copy.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(canvas, 0, 0);
  const data = context.getImageData(0, 0, canvas.width, canvas.height).data;
  const colours = new Set<string>();
  for (let i = 0; i < data.length; i += 4) {
    if (data[i] === 255 && data[i + 1] === 0 && data[i + 2] === 255) continue;
    colours.add(`${data[i]},${data[i + 1]},${data[i + 2]}`);
  }
  return { distinctColours: colours.size, colours: [...colours].slice(0, 20) };
}
