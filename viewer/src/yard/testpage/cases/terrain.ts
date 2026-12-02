// M2-01: the GPU terrain (height texture + positionNode) next to the CPU mirror. Plane z = 0.2 * north + 0.1 * east,
// seen from the east with an orthographic camera at 80 px/m: for each probe column the topmost
// terrain pixel row must be where the mirror's height puts it. Reports the rows for the Python test.
import * as THREE from "three";
import type { Terrain } from "../../../pack";
import { buildGpuTerrain } from "../../render/terrain";
import { buildGroundMirror, pickDown } from "../../interact/raycast";
import type { CaseContext, CaseResult } from "../main";

const PPM = 80;
const CLEAR = [255, 0, 255];

function plane(n: number, cell: number): Terrain {
  const z = new Float32Array(n * n), status = new Uint8Array(n * n).fill(1), zeros = new Float32Array(n * n);
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) z[r * n + c] = 0.2 * (10 - r * cell) + 0.1 * (c * cell); // both axes, so a flipped column or row fails
  return { width: n, height: n, cell, x0: 0, y0: 10, z, status, deriveStatus: status.slice(), flowStatus: status.slice(),
    slope: new Float32Array(n * n).fill(20), aspect: zeros, flowDir: zeros, flowAcc: zeros };
}

export function run({ canvas, adapter }: CaseContext): CaseResult {
  const cap = Number(new URLSearchParams(location.search).get("cap") ?? 256);
  const t = plane(51, 0.2);
  const terrain = buildGpuTerrain(t, cap);
  const scene = new THREE.Scene();
  scene.add(terrain.mesh);
  const W = canvas.width, H = canvas.height;
  // From the east looking west: screen right is north. The frame spans north -1..~15, height -1..~5.
  const camera = new THREE.OrthographicCamera(-W / 2 / PPM, W / 2 / PPM, H / 2 / PPM, -H / 2 / PPM, 0.1, 100);
  camera.position.set(30, 3, -5);
  camera.lookAt(0, 1, -5);
  adapter.renderer.setClearColor(0xff00ff);
  adapter.render(scene, camera);
  const copy = document.createElement("canvas");
  copy.width = W; copy.height = H;
  const context = copy.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(canvas, 0, 0);
  const data = context.getImageData(0, 0, W, H).data;
  const mirror = buildGroundMirror(t);
  camera.updateMatrixWorld();
  // Orthographic, tilted a little from the east: in a column of constant north the band's two edges are the
  // far (x = 0) and near (x = 10) edges, at the mirror's height there.
  const rowOf = (east: number, north: number): number => {
    const hit = pickDown(mirror, east, north);
    if (!hit) return NaN;
    return (1 - new THREE.Vector3(east, hit.h, -north).project(camera).y) / 2 * H;
  };
  const probes = [2, 4, 7, 9].map(north => {
    const px = Math.floor(W / 2 + (north - 5) * PPM); // screen right = north
    let top = -1, bottom = -1;
    for (let y = 0; y < H; y++) {
      const i = (y * W + px) * 4;
      const clear = data[i] === CLEAR[0] && data[i + 1] === CLEAR[1] && data[i + 2] === CLEAR[2];
      if (!clear) { if (top < 0) top = y; bottom = y; }
    }
    const far = rowOf(0.01, north), near = rowOf(9.99, north); // which one is on top depends on the east slope
    return { north, px, top, bottom, expectedTop: Math.min(far, near), expectedBottom: Math.max(far, near) };
  });
  return { probes, grid: terrain.grid };
}
