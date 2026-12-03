// Ground paint as a texture window (spec §6.5, M5-03). Pure and node-testable: no three.js here.
// Paint lives on a global 0.10 m lattice in EPSG:2955 (doc/paint.ts); the terrain lives in metres from the
// pack origin. The window offsets are computed in doubles, because the origin need not be a lattice point.
import { CELL_M, PaintRefused } from "../doc/paint.ts";
import type { Paint } from "../doc/paint.ts";

/** Cells steeper than this sample their detail in three planes (spec §8.3). Strictly above. */
export const TRIPLANAR_ABOVE_PCT = 20;
export const useTriplanar = (slopePct: number): boolean => slopePct > TRIPLANAR_ABOVE_PCT;

/** Reference formula for the blend weights of the x, y and z planes (splat.ts mirrors it in TSL; the pixel tests do not exercise it). Blend weights of the x, y and z planes from a surface normal: |n| over the sum of |n|. */
export function triplanarWeights(n: [number, number, number]): [number, number, number] {
  const a = [Math.abs(n[0]), Math.abs(n[1]), Math.abs(n[2])];
  const sum = a[0] + a[1] + a[2] || 1;
  return [a[0] / sum, a[1] / sum, a[2] / sum];
}

export interface PaintWindow {
  /** Lattice index of the window's west column and south row. */
  i0: number;
  j0: number;
  w: number;
  h: number;
  /** West and south edges of the window in pack-local metres (east, north). */
  localX0: number;
  localY0: number;
  /** Row-major from the south row; class index + 1, 0 = unpainted. */
  data: Uint8Array;
}

/** The bounding window of the painted cells, or null when nothing is painted. Refuses (never crops) a window wider than `maxSide`. */
export function paintWindow(paint: Paint | null, originE: number, originN: number, maxSide: number): PaintWindow | null {
  if (!paint || paint.runs.length === 0) return null;
  if (paint.cell_m !== CELL_M) throw new PaintRefused(`The paint uses a ${paint.cell_m} m cell; this viewer draws ${CELL_M} m cells.`);
  let i0 = Infinity, i1 = -Infinity, j0 = Infinity, j1 = -Infinity;
  for (const [j, i, n] of paint.runs) {
    i0 = Math.min(i0, i); i1 = Math.max(i1, i + n - 1);
    j0 = Math.min(j0, j); j1 = Math.max(j1, j);
  }
  const w = i1 - i0 + 1, h = j1 - j0 + 1;
  if (w > maxSide || h > maxSide) throw new PaintRefused(`The painted area is too large for this device (${w} x ${h} cells, limit ${maxSide}). Paint less ground or use a larger screen.`);
  const data = new Uint8Array(w * h);
  for (const [j, i, n, c] of paint.runs) for (let k = 0; k < n; k++) data[(j - j0) * w + (i + k - i0)] = c + 1;
  return { i0, j0, w, h, localX0: i0 * CELL_M - originE, localY0: j0 * CELL_M - originN, data };
}
