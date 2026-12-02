// Raster helpers shared by the grading kernel. Mirrors src/slopepack/grading.py.
// Layout: row-major, row 0 is the north edge, heights live at cell centres.
// Coordinates are local metres from the pack origin (float32 stays small, spec §11).

export type HeightArray = Float32Array | Float64Array;

export interface Grid {
  x0: number; // west edge
  yTop: number; // north edge
  cell: number; // cell size, metres
  nx: number; // columns
  ny: number; // rows
}

export function cellCentre(g: Grid, row: number, col: number): [number, number] {
  return [g.x0 + (col + 0.5) * g.cell, g.yTop - (row + 0.5) * g.cell];
}

/** Crossing-number point-in-polygon. The ring may be open or closed. */
export function pointInRing(x: number, y: number, ring: readonly (readonly [number, number])[]): boolean {
  let inside = false;
  const n = ring.length;
  for (let i = 0, j = n - 1; i < n; j = i++) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

export function distToSegment(
  px: number,
  py: number,
  ax: number,
  ay: number,
  bx: number,
  by: number,
): number {
  const dx = bx - ax;
  const dy = by - ay;
  const len2 = dx * dx + dy * dy;
  let t = len2 === 0 ? 0 : ((px - ax) * dx + (py - ay) * dy) / len2;
  t = Math.max(0, Math.min(1, t));
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

/** Bilinear sample at (x, y); clamps to the grid edge (same as terrain.sample_bilinear). */
export function sampleBilinear(z: HeightArray, g: Grid, x: number, y: number): number {
  const fx = Math.min(Math.max((x - g.x0) / g.cell - 0.5, 0), g.nx - 1);
  const fy = Math.min(Math.max((g.yTop - y) / g.cell - 0.5, 0), g.ny - 1);
  const c0 = Math.min(Math.floor(fx), g.nx - 2 < 0 ? 0 : g.nx - 2);
  const r0 = Math.min(Math.floor(fy), g.ny - 2 < 0 ? 0 : g.ny - 2);
  const c1 = Math.min(c0 + 1, g.nx - 1);
  const r1 = Math.min(r0 + 1, g.ny - 1);
  const tx = fx - c0;
  const ty = fy - r0;
  const top = z[r0 * g.nx + c0] * (1 - tx) + z[r0 * g.nx + c1] * tx;
  const bot = z[r1 * g.nx + c0] * (1 - tx) + z[r1 * g.nx + c1] * tx;
  return top * (1 - ty) + bot * ty;
}
