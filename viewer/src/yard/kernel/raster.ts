// Raster helpers shared by the grading kernel. Mirrors src/slopepack/terrain.py and grading.py.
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

/**
 * Crossing-number point-in-polygon. The ring may be open or closed.
 * Boundary rule: a point exactly on a left or bottom edge counts as inside, on a right or top
 * edge as outside. grading.py uses the identical arithmetic, so both sides agree; shapely
 * (used elsewhere in the engine) excludes all boundary points, so only a cell centre lying
 * exactly on a pad edge can differ from it.
 */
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

/**
 * Bilinear sample at (x, y), the same as terrain.sample_bilinear: NaN outside the hull of the
 * cell centres or when any of the 4 surrounding values is not finite. Never guesses.
 */
export function sampleBilinear(z: HeightArray, g: Grid, x: number, y: number): number {
  const fx = (x - g.x0) / g.cell - 0.5;
  const fy = (g.yTop - y) / g.cell - 0.5;
  const c0 = Math.floor(fx);
  const r0 = Math.floor(fy);
  if (c0 < 0 || r0 < 0 || c0 + 1 >= g.nx || r0 + 1 >= g.ny) return NaN;
  const tx = fx - c0;
  const ty = fy - r0;
  const a = z[r0 * g.nx + c0];
  const b = z[r0 * g.nx + c0 + 1];
  const c = z[(r0 + 1) * g.nx + c0];
  const d = z[(r0 + 1) * g.nx + c0 + 1];
  if (!(Number.isFinite(a) && Number.isFinite(b) && Number.isFinite(c) && Number.isFinite(d))) return NaN;
  return (1 - tx) * (1 - ty) * a + tx * (1 - ty) * b + (1 - tx) * ty * c + tx * ty * d;
}
