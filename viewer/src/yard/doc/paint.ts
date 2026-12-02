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

/** The document's `paint` after one stroke (null when nothing is painted at all). */
export function paintStroke(paint: Paint | null, points: number[][], radiusM: number, paintClass: string): Paint | null {
  const index = (CLASSES as readonly string[]).indexOf(paintClass);
  if (index < 0) throw new PaintRefused(`\`${paintClass}\` is not a paint class; use one of ${CLASSES.join(", ")}.`);
  if (!points.every((p) => p.slice(0, 2).every((v) => v >= 0 && v <= MAX_COORD_M))) throw new PaintRefused("Stroke points must be EPSG:2955 metres (0 to 10,000,000).");
  const cells = paint ? decode(paint.runs) : new Map<string, number>();
  const marked = new Set<string>();
  const pts = points.map((p) => [p[0], p[1]] as [number, number]);
  const pairs = pts.length > 1 ? pts.slice(0, -1).map((p, n) => [p, pts[n + 1]] as const) : [[pts[0], pts[0]] as const];
  let budget = MAX_EVALUATIONS;
  for (const [a, b] of pairs) budget -= segmentCells(a, b, radiusM, marked, budget);
  for (const k of marked) cells.set(k, index);
  if (cells.size === 0) return null;
  const runs = encode(cells);
  if (runs.length > MAX_RUNS) throw new PaintRefused("The paint is too detailed to store. Paint in broader strokes.");
  return { raster_sha256: rasterSha256(runs), classes: classesPresent(cells), cell_m: CELL_M, runs };
}
