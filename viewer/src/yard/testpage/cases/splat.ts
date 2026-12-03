// M5-03: ground paint on the GPU terrain, seen from straight above (orthographic, 100 px/m, the pixel grid
// on the 0.10 m lattice). `fixture=disk`: a 1.0 m paint disk; `fixture=fold`: derived slope 10 % west, 30 % east.
// `view=id|final|triplanar` picks the splat view. The page only reports pixels; the Python test decides.
import * as THREE from "three";
import type { Terrain } from "../../../pack";
import { buildGpuTerrain } from "../../render/terrain";
import { applySplat } from "../../render/splat";
import type { SplatView } from "../../render/splat";
import { paintWindow } from "../../render/paint-texture";
import { paintStroke } from "../../doc/paint";
import type { CaseContext, CaseResult } from "../main";

const PPM = 100;
const NX = 31, NY = 21, CELL = 0.2; // 6 m x 4 m, east 0..6, north 0..4
const ORIGIN_E = 500_000, ORIGIN_N = 5_650_000;

function ground(slopeAt: (col: number) => number): Terrain {
  const n = NX * NY, z = new Float32Array(n), slope = new Float32Array(n), ones = new Uint8Array(n).fill(1), zeros = new Float32Array(n);
  for (let r = 0; r < NY; r++) for (let c = 0; c < NX; c++) { slope[r * NX + c] = slopeAt(c); z[r * NX + c] = 0; }
  return { width: NX, height: NY, cell: CELL, x0: 0, y0: 4, z, status: ones, deriveStatus: ones.slice(), flowStatus: ones.slice(), slope, aspect: zeros, flowDir: zeros, flowAcc: zeros };
}

function read(canvas: HTMLCanvasElement): Uint8ClampedArray {
  const copy = document.createElement("canvas");
  copy.width = canvas.width; copy.height = canvas.height;
  const context = copy.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(canvas, 0, 0);
  return context.getImageData(0, 0, canvas.width, canvas.height).data;
}

export function run({ canvas, adapter, search }: CaseContext): CaseResult {
  const fixture = search.get("fixture") ?? "disk", view = (search.get("view") ?? "id") as SplatView;
  const W = canvas.width, H = canvas.height;
  const scene = new THREE.Scene();
  scene.add(new THREE.AmbientLight(0xffffff, 1));
  const camera = new THREE.OrthographicCamera(-W / 2 / PPM, W / 2 / PPM, H / 2 / PPM, -H / 2 / PPM, 0.1, 100);
  camera.up.set(0, 0, -1); // screen up is north
  camera.position.set(3, 10, -2);
  camera.lookAt(3, 0, -2);
  adapter.renderer.setClearColor(0xff00ff);
  const shoot = (): Uint8ClampedArray => { adapter.render(scene, camera); return read(canvas); };

  if (fixture === "fold") {
    const terrain = buildGpuTerrain(ground(c => (c < 15 ? 10 : 30)), 256);
    scene.add(terrain.mesh);
    applySplat(terrain, null, view);
    const data = shoot();
    // Terrain pixels run x = 60..660, y = 40..440 on a 720 x 480 canvas (the view is 7.2 x 4.8 m, centred on the lot).
    const x0 = Math.round(W / 2 - 3 * PPM), y0 = Math.round(H / 2 - 2 * PPM) + 5;
    const columns: number[] = [];
    for (let x = x0; x < x0 + 6 * PPM; x++) {
      let white = 0, total = 0;
      for (let y = y0; y < y0 + 4 * PPM - 10; y++) { total++; if (data[(y * W + x) * 4] === 255) white++; }
      columns.push(white / total);
    }
    return { columns, foldPx: 14.5 * CELL * PPM, cellPx: CELL * PPM };
  }

  const terrain = buildGpuTerrain(ground(() => 5), 256);
  scene.add(terrain.mesh);
  // An asymmetric pair: a lawn disk at local (3, 2) and a small gravel disk at (1, 3), so a shift, a flip or swapped axes shows.
  const paint = paintStroke(paintStroke(null, [[ORIGIN_E + 3, ORIGIN_N + 2]], 1.0, "lawn"), [[ORIGIN_E + 1, ORIGIN_N + 3]], 0.3, "gravel");
  const win = paintWindow(paint, ORIGIN_E, ORIGIN_N, 1024);
  const splat = applySplat(terrain, win, view);
  const data = shoot();
  if (view === "id") {
    type Box = { count: number; x0: number; x1: number; y0: number; y1: number };
    const box = (): Box => ({ count: 0, x0: Infinity, x1: -Infinity, y0: Infinity, y1: -Infinity });
    const lawn = box(), gravel = box();
    let stray = 0;
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const i = (y * W + x) * 4, r = data[i], g = data[i + 1], b = data[i + 2];
      const target = r === 255 && g === 0 && b === 0 ? lawn : r === 0 && g === 0 && b === 255 ? gravel : null;
      if (target) {
        target.count++; target.x0 = Math.min(target.x0, x); target.x1 = Math.max(target.x1, x);
        target.y0 = Math.min(target.y0, y); target.y1 = Math.max(target.y1, y);
      } else if (!(r === 0 && g === 0 && b === 0) && !(r === 255 && g === 0 && b === 255)) stray++; // not terrain-black, not clear
    }
    return { lawn, gravel, strayPixels: stray };
  }
  // final: the disk's middle differs from the unpainted corner, and the corner equals the unsplatted terrain.
  const at = (e: number, n: number, d: Uint8ClampedArray): string => {
    const x = Math.round(W / 2 + (e - 3) * PPM), y = Math.round(H / 2 - (n - 2) * PPM), i = (y * W + x) * 4;
    return `${d[i]},${d[i + 1]},${d[i + 2]}`;
  };
  const withPaint = [at(3, 2, data), at(0.5, 0.5, data)];
  splat.dispose();
  const bare = shoot();
  return { paintedDiffers: withPaint[0] !== at(3, 2, bare), unpaintedSame: withPaint[1] === at(0.5, 0.5, bare), withPaint };
}
