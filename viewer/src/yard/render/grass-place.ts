// Where the grass blades stand (spec §8.3, M5-04). Pure: no three.js, so Node tests the counts exactly.
// The disk around the camera target is walked cell by cell on the 0.10 m paint lattice. Every cell of the
// disk owns an equal share cap / N of the tier's blade cap, and only lawn cells spend theirs, so the count
// is cap x (lawn cells / disk cells) and no blade can stand on a cell that is not lawn.
import { CELL_M } from "../doc/paint.ts";
import { WIND_DEFAULT } from "./wind.ts";

/** Blade shape in metres. leanMax is the tip's sideways arch at full length, before wind. */
export const BLADE = { height: 0.25, width: 0.04, leanMax: 0.09 } as const;

/** The farthest a blade tip or edge can reach from its base, seen from above. */
export const bladeReach = (windStrength: number): number =>
  BLADE.leanMax + BLADE.width / 2 + windStrength * (WIND_DEFAULT.a1 + WIND_DEFAULT.a2);

export interface PlaceOptions {
  /** Is the 0.10 m lattice cell (i, j) lawn? Absolute EPSG:2955 lattice indices. */
  lawnAt: (i: number, j: number) => boolean;
  /** Disk centre in EPSG:2955 metres; snapped to the nearest lattice vertex. */
  centreE: number;
  centreN: number;
  radiusM: number;
  /** The tier's blade cap for a disk that is all lawn. */
  cap: number;
  /** Pack origin (EPSG:2955) that local scene metres are measured from. */
  originE: number;
  originN: number;
  /** Ground height at pack-local (east, north); NaN where the ground has no data. */
  groundAt: (east: number, north: number) => number;
}

export interface BladeSet {
  count: number;
  /** x (east), y (height), z (minus north) per blade, pack-local metres. */
  base: Float32Array;
  /** 0 <= seed < 1 per blade: rotation, height and lean variation. */
  seed: Float32Array;
  /** Cells in the disk, and how many of them are lawn. */
  diskCells: number;
  lawnCells: number;
  /** Blades that would have stood over ground with no height; they are not placed. */
  dropped: number;
}

/** A deterministic hash of three integers to [0, 1). */
function hash01(a: number, b: number, c: number): number {
  let h = Math.imul(a | 0, 0x27d4eb2d) ^ Math.imul(b | 0, 0x165667b1) ^ Math.imul(c | 0, 0x9e3779b1);
  h = Math.imul(h ^ (h >>> 15), 0x85ebca6b);
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

function* diskCells(ci: number, cj: number, radiusM: number): Generator<[number, number]> {
  const R = Math.round((2 * radiusM) / CELL_M); // radius in half cells
  const R2 = R * R;
  const reach = Math.ceil(R / 2); // cells; the cell test below is in half cells
  for (let dj = -reach; dj < reach; dj++)
    for (let di = -reach; di < reach; di++)
      if ((2 * di + 1) ** 2 + (2 * dj + 1) ** 2 <= R2) yield [ci + di, cj + dj];
}

export function placeBlades(o: PlaceOptions): BladeSet {
  const ci = Math.round(o.centreE / CELL_M), cj = Math.round(o.centreN / CELL_M);
  let n = 0;
  for (const _ of diskCells(ci, cj, o.radiusM)) n++;
  const base = new Float32Array(o.cap * 3);
  const seed = new Float32Array(base.length / 3);
  let lawnCells = 0, count = 0, dropped = 0;
  for (const [i, j] of diskCells(ci, cj, o.radiusM)) {
    if (!o.lawnAt(i, j)) continue;
    // Integer arithmetic: the k-th lawn cell gets floor((k+1) cap / N) - floor(k cap / N) blades.
    const here = Math.floor(((lawnCells + 1) * o.cap) / n) - Math.floor((lawnCells * o.cap) / n);
    for (let m = 0; m < here; m++) {
      const e = (i + 0.05 + 0.9 * hash01(i, j, 2 * m)) * CELL_M, nn = (j + 0.05 + 0.9 * hash01(i, j, 2 * m + 1)) * CELL_M;
      const le = e - o.originE, ln = nn - o.originN;
      const h = o.groundAt(le, ln);
      if (!Number.isFinite(h)) { dropped++; continue; }
      base[count * 3] = le; base[count * 3 + 1] = h; base[count * 3 + 2] = -ln;
      seed[count] = hash01(i, j, 0x40000000 + m);
      count++;
    }
    lawnCells++;
  }
  return { count, base: base.subarray(0, count * 3), seed: seed.subarray(0, count), diskCells: n, lawnCells, dropped };
}
