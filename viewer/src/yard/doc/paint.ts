// Ground paint: a sparse class raster on a global 0.10 m lattice (spec §6.5, M5-03). The same
// arithmetic, in the same order, as src/slopepack/paint.py; tests/fixtures/yard/ops/paint.json holds
// the bytes both must give. Paint is a design layer: it never changes the measured ground.
import { canonicalJson } from "./canonical.ts";
import { sha256Hex } from "./sha256.ts";

export const CELL_M = 0.1;
export const CLASSES = ["lawn", "mulch", "gravel", "pavers", "flagstone", "soil"] as const;
export type PaintClass = (typeof CLASSES)[number];
/** Cell centres tested per stroke (all segments together); a bigger stroke is refused. */
export const MAX_EVALUATIONS = 1_000_000;
/** Runs in one raster. */
export const MAX_RUNS = 200_000;
/** Stroke points lie in 0..1e7 (EPSG:2955 northings reach 1e7). */
export const MAX_COORD_M = 10_000_000;

/** [row j, first column i, length, class index] */
export type Run = [number, number, number, number];
export interface Paint { raster_sha256: string; classes: PaintClass[]; cell_m: number; runs: Run[] }
export class PaintRefused extends Error {}

const key = (i: number, j: number): string => `${i},${j}`;
type Cells = Map<string, number>;

export function decode(runs: Run[]): Cells {
  const cells: Cells = new Map();
  for (const [j, i0, n, c] of runs) for (let i = i0; i < i0 + n; i++) cells.set(key(i, j), c);
  return cells;
}

export function encode(cells: Cells): Run[] {
  const all = Array.from(cells, ([k, c]) => {
    const [i, j] = k.split(",").map(Number);
    return { i, j, c };
  }).sort((a, b) => a.j - b.j || a.i - b.i);
  const runs: Run[] = [];
  for (const { i, j, c } of all) {
    const last = runs[runs.length - 1];
    if (last && last[0] === j && last[3] === c && last[1] + last[2] === i) last[2] += 1;
    else runs.push([j, i, 1, c]);
  }
  return runs;
}

export const rasterSha256 = (runs: Run[]): string => sha256Hex(canonicalJson(runs));

export function classesPresent(cells: Cells): PaintClass[] {
  const used = new Set(cells.values());
  return CLASSES.filter((_, k) => used.has(k));
}

/** Marks the cells within r of segment a-b into `into`; returns the cell centres tested. */
function segmentCells(a: [number, number], b: [number, number], r: number, into: Set<string>, budget: number): number {
  const h = CELL_M;
  const i0 = Math.floor((Math.min(a[0], b[0]) - r) / h) - 1;
  const i1 = Math.floor((Math.max(a[0], b[0]) + r) / h) + 1;
  const j0 = Math.floor((Math.min(a[1], b[1]) - r) / h) - 1;
  const j1 = Math.floor((Math.max(a[1], b[1]) + r) / h) + 1;
  const spent = (i1 - i0 + 1) * (j1 - j0 + 1);
  if (spent > budget) throw new PaintRefused("That stroke covers too much ground at once. Paint it in several strokes.");
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len2 = dx * dx + dy * dy;
  for (let i = i0; i <= i1; i++) {
    const cx = (i + 0.5) * h;
    for (let j = j0; j <= j1; j++) {
      const cy = (j + 0.5) * h;
      let t = 0;
      if (len2 > 0) {
        t = ((cx - a[0]) * dx + (cy - a[1]) * dy) / len2;
        t = t < 0 ? 0 : t > 1 ? 1 : t;
      }
      const px = a[0] + t * dx;
      const py = a[1] + t * dy;
      if ((cx - px) * (cx - px) + (cy - py) * (cy - py) <= r * r) into.add(key(i, j));
    }
  }
  return spent;
}

/** Cells whose centre is inside the ring (even-odd, half-open). Mirrors paint.py. */
/** Returns the work spent (cells in the box plus row x edge tests). */
function ringCells(ring: [number, number][], into: Set<string>): number {
  const h = CELL_M;
  const i0 = Math.floor(Math.min(...ring.map((p) => p[0])) / h) - 1;
  const i1 = Math.floor(Math.max(...ring.map((p) => p[0])) / h) + 1;
  const j0 = Math.floor(Math.min(...ring.map((p) => p[1])) / h) - 1;
  const j1 = Math.floor(Math.max(...ring.map((p) => p[1])) / h) + 1;
  const spent = (i1 - i0 + 1) * (j1 - j0 + 1) + (j1 - j0 + 1) * ring.length;
  if (spent > MAX_EVALUATIONS) throw new PaintRefused("That shape covers too much ground at once. Fill it in parts.");
  const edges = ring.map((p, n) => [p, ring[(n + 1) % ring.length]] as const);
  for (let j = j0; j <= j1; j++) {
    const cy = (j + 0.5) * h;
    const crossings: number[] = [];
    for (const [[px, py], [qx, qy]] of edges) {
      if (py > cy !== qy > cy) crossings.push(px + ((cy - py) * (qx - px)) / (qy - py));
    }
    crossings.sort((a, b) => a - b);
    for (let k = 0; k + 1 < crossings.length; k += 2) {
      const lo = Math.ceil(crossings[k] / h - 0.5);
      const hi = Math.ceil(crossings[k + 1] / h - 0.5) - 1;
      for (let i = lo - 1; i <= hi + 1; i++) {
        const cx = (i + 0.5) * h;
        if (crossings[k] <= cx && cx < crossings[k + 1]) into.add(key(i, j));
      }
    }
  }
  return spent;
}

/** The lattice cells [i, j] whose centre is inside the ring (even-odd). Used for the mean ground under a shape. */
export function cellsInRing(ring: [number, number][]): [number, number][] {
  const found = new Set<string>();
  void ringCells(ring, found);
  return Array.from(found, (k) => k.split(",").map(Number) as [number, number]);
}

/** The document's `paint` after one stroke (null when nothing is painted at all). */
export function paintStroke(paint: Paint | null, points: number[][], radiusM: number, paintClass: string, mode: "brush" | "fill" = "brush"): Paint | null {
  const index = (CLASSES as readonly string[]).indexOf(paintClass);
  if (index < 0) throw new PaintRefused(`\`${paintClass}\` is not a paint class; use one of ${CLASSES.join(", ")}.`);
  if (!points.every((p) => p.slice(0, 2).every((v) => v >= 0 && v <= MAX_COORD_M))) throw new PaintRefused("Stroke points must be EPSG:2955 metres (0 to 10,000,000).");
  const cells = paint ? decode(paint.runs) : new Map<string, number>();
  const marked = new Set<string>();
  const pts = points.map((p) => [p[0], p[1]] as [number, number]);
  if (mode === "fill" && pts.length < 3) throw new PaintRefused("A fill needs a ring of at least 3 points.");
  let budget = MAX_EVALUATIONS;
  if (mode !== "brush" && mode !== "fill") throw new PaintRefused(`\`${mode}\` is not a paint mode; use brush or fill.`);
  if (mode === "fill") budget -= ringCells(pts, marked);
  const pairs = mode === "fill" ? pts.map((p, n) => [p, pts[(n + 1) % pts.length]] as const) : pts.length > 1 ? pts.slice(0, -1).map((p, n) => [p, pts[n + 1]] as const) : [[pts[0], pts[0]] as const];
  for (const [a, b] of pairs) budget -= segmentCells(a, b, radiusM, marked, budget);
  for (const k of marked) cells.set(k, index);
  if (cells.size === 0) return null;
  const runs = encode(cells);
  if (runs.length > MAX_RUNS) throw new PaintRefused("The paint is too detailed to store. Paint in broader strokes.");
  return { raster_sha256: rasterSha256(runs), classes: classesPresent(cells), cell_m: CELL_M, runs };
}
