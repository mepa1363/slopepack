// M3-10: the terrain overlay texture is drawn unlit, so its pixels equal the palette bytes. A flat
// plane seen from above, orthographic: left half slope class 10-20 %, right half cut/fill (blue fill),
// then the overlay is cleared and the vertex colours show again. Reports the centre pixel of each half.
import * as THREE from "three";
import type { Terrain } from "../../../pack";
import { buildGpuTerrain } from "../../render/terrain";
import { FILL_RGB, SLOPE_PALETTE } from "../../kernel/overlays";
import type { CaseContext, CaseResult } from "../main";

const N = 21;
function flat(): Terrain {
  const z = new Float32Array(N * N), status = new Uint8Array(N * N).fill(1), zeros = new Float32Array(N * N);
  return { width: N, height: N, cell: 1, x0: 0, y0: 20, z, status, deriveStatus: status.slice(), flowStatus: status.slice(),
    slope: zeros.slice(), aspect: zeros, flowDir: zeros, flowAcc: zeros };
}

export function run({ canvas, adapter }: CaseContext): CaseResult {
  const terrain = buildGpuTerrain(flat(), 64);
  const scene = new THREE.Scene();
  scene.add(terrain.mesh);
  const W = canvas.width, H = canvas.height;
  const camera = new THREE.OrthographicCamera(-12, 12, 12 * H / W, -12 * H / W, 0.1, 100);
  camera.position.set(10, 20, -10);
  camera.up.set(0, 0, -1);
  camera.lookAt(10, 0, -10);
  adapter.renderer.setClearColor(0xff00ff);
  const copy = document.createElement("canvas");
  copy.width = W; copy.height = H;
  const context = copy.getContext("2d", { willReadFrequently: true })!;
  const pixel = (x: number, y: number): number[] => { const d = context.getImageData(x, y, 1, 1).data; return [d[0]!, d[1]!, d[2]!]; };
  const shoot = (): void => { adapter.render(scene, camera); context.drawImage(canvas, 0, 0); };
  const rgba = new Uint8Array(N * N * 4);
  for (let r = 0; r < N; r++) for (let c = 0; c < N; c++) {
    const i = (r * N + c) * 4, rgb = c < 11 ? SLOPE_PALETTE[3]! : FILL_RGB;
    rgba.set([rgb[0], rgb[1], rgb[2], 255], i);
  }
  const left = [Math.floor(W / 2 - 4 * W / 24), Math.floor(H / 2)], right = [Math.floor(W / 2 + 4 * W / 24), Math.floor(H / 2)];
  shoot();
  const before = pixel(left[0]!, left[1]!);
  terrain.setOverlay(rgba);
  shoot();
  const edge = (m: number): number[] => pixel(Math.floor(W / 2 + (m - 10) * W / 24), left[1]!);
  const out = { edgeIn: edge(10.3), edgeOut: edge(10.7), left: pixel(left[0]!, left[1]!), right: pixel(right[0]!, right[1]!), before };
  terrain.setOverlay(null);
  shoot();
  return { ...out, cleared: pixel(left[0]!, left[1]!), expectLeft: [...SLOPE_PALETTE[3]!], expectRight: [...FILL_RGB] };
}
