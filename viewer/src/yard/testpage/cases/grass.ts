// M5-04: near-field grass with the splat `id` view under it (lawn red, gravel blue, unpainted black), seen from
// straight above at 100 px/m. East half of the lot is lawn with a 1 m gravel square in it. Blades are flat green.
// The page reports pixel counts; the Python test decides.
import * as THREE from "three";
import type { Terrain } from "../../../pack";
import { buildGpuTerrain } from "../../render/terrain";
import { applySplat } from "../../render/splat";
import { paintWindow } from "../../render/paint-texture";
import { createGrass } from "../../render/grass";
import { placeBlades, bladeReach } from "../../render/grass-place";
import { windUniforms } from "../../render/wind-node";
import { decode, paintStroke } from "../../doc/paint";
import type { CaseContext, CaseResult } from "../main";

const PPM = 100, NX = 31, NY = 21, CELL = 0.2, OE = 500_000, ON = 5_650_000;

function ground(): Terrain {
  const n = NX * NY, ones = new Uint8Array(n).fill(1), zeros = new Float32Array(n);
  return { width: NX, height: NY, cell: CELL, x0: 0, y0: 4, z: new Float32Array(n), status: ones, deriveStatus: ones.slice(), flowStatus: ones.slice(),
    slope: new Float32Array(n).fill(5), aspect: zeros, flowDir: zeros, flowAcc: zeros };
}

export function run({ canvas, adapter, search }: CaseContext): CaseResult {
  const cap = Number(search.get("cap") ?? 5000), radius = Number(search.get("r") ?? 2.5);
  const W = canvas.width, H = canvas.height;
  const ring = (e0: number, n0: number, e1: number, n1: number): number[][] => [[OE + e0, ON + n0], [OE + e1, ON + n0], [OE + e1, ON + n1], [OE + e0, ON + n1]];
  let paint = paintStroke(null, ring(3, 0, 6, 4), 0, "lawn", "fill");
  paint = paintStroke(paint, ring(4, 1, 5, 2), 0, "gravel", "fill");
  const cells = decode(paint!.runs);
  const lawnAt = (i: number, j: number): boolean => cells.get(`${i},${j}`) === 0;

  const terrain = buildGpuTerrain(ground(), 256);
  const scene = new THREE.Scene();
  scene.add(terrain.mesh);
  applySplat(terrain, paintWindow(paint, OE, ON, 1024), "id");
  const set = placeBlades({ lawnAt, centreE: OE + 3, centreN: ON + 2, radiusM: radius, cap, originE: OE, originN: ON, groundAt: () => 0 });
  const grass = createGrass(cap, "id");
  grass.set(set);
  scene.add(grass.mesh);

  const camera = new THREE.OrthographicCamera(-W / 2 / PPM, W / 2 / PPM, H / 2 / PPM, -H / 2 / PPM, 0.1, 100);
  camera.up.set(0, 0, -1);
  camera.position.set(3, 10, -2);
  camera.lookAt(3, 0, -2);
  adapter.renderer.setClearColor(0xff00ff);
  windUniforms.time.value = 0;
  adapter.render(scene, camera);
  const copy = document.createElement("canvas");
  copy.width = W; copy.height = H;
  const context = copy.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(canvas, 0, 0);
  const data = context.getImageData(0, 0, W, H).data;

  const reach = bladeReach(windUniforms.strength.value as number) + 1 / PPM;
  const near = (e: number, n: number): boolean => { // within `reach` of some lawn cell (a rectangle)
    const k = Math.ceil(reach / 0.1) + 1, i0 = Math.floor((OE + e) / 0.1), j0 = Math.floor((ON + n) / 0.1);
    for (let j = j0 - k; j <= j0 + k; j++) for (let i = i0 - k; i <= i0 + k; i++) {
      if (!lawnAt(i, j)) continue;
      const dx = Math.max(i * 0.1 - (OE + e), 0, (OE + e) - (i + 1) * 0.1), dy = Math.max(j * 0.1 - (ON + n), 0, (ON + n) - (j + 1) * 0.1);
      if (Math.hypot(dx, dy) <= reach) return true;
    }
    return false;
  };
  let green = 0, far = 0, hole = 0, west = 0;
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const i = (y * W + x) * 4;
    if (!(data[i] === 0 && data[i + 1] === 255 && data[i + 2] === 0)) continue;
    green++;
    const e = 3 + (x + 0.5 - W / 2) / PPM, n = 2 - (y + 0.5 - H / 2) / PPM;
    if (!near(e, n)) far++;
    if (e > 4 + reach && e < 5 - reach && n > 1 + reach && n < 2 - reach) hole++;
    if (e < 3 - reach) west++;
  }
  return { bladesPlaced: set.count, expectedBlades: Math.floor((set.lawnCells * cap) / set.diskCells) - set.dropped, lawnCells: set.lawnCells, diskCells: set.diskCells,
    greenPixels: green, farFromLawn: far, inHoleCore: hole, inWestHalf: west, reach };
}
