// Preview wall height: the step between the two sides of a line, sampled every `step` metres.
// Mirrors design.wall_heights (the engine value, which adds the 2-sigma range and the permit
// rule). A side inside a designed terrace has that terrace's level; any other side is the
// existing ground taken on the wall line. Previews carry no sigma and never say pass or fail.
import { distToSegment, pointInRing, sampleBilinear, type Grid, type HeightArray } from "./raster.ts";
import type { TerraceSpec } from "./stamps.ts";

export const WALL_STEP_M = 0.25;
export const SIDE_OFFSET_M = 0.25;

type Pt = [number, number];

function lineLength(line: Pt[]): number {
  let L = 0;
  for (let i = 1; i < line.length; i++) L += Math.hypot(line[i][0] - line[i - 1][0], line[i][1] - line[i - 1][1]);
  return L;
}

function interpolate(line: Pt[], s: number): Pt {
  let rest = Math.max(0, s);
  for (let i = 1; i < line.length; i++) {
    const [ax, ay] = line[i - 1];
    const [bx, by] = line[i];
    const len = Math.hypot(bx - ax, by - ay);
    if (rest <= len || i === line.length - 1) {
      const t = len === 0 ? 0 : Math.min(rest / len, 1);
      return [ax + t * (bx - ax), ay + t * (by - ay)];
    }
    rest -= len;
  }
  return line[0];
}

/** Inside or on the boundary, like shapely `covers` in the engine (pointInRing alone drops right/top edges). */
function covers(x: number, y: number, ring: [number, number][]): boolean {
  if (pointInRing(x, y, ring)) return true;
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i];
    const b = ring[(i + 1) % ring.length];
    if (distToSegment(x, y, a[0], a[1], b[0], b[1]) <= 1e-9) return true;
  }
  return false;
}

const mm = (v: number) => Math.round(v * 1000) / 1000;

export interface WallPreview {
  samples: { chainage: number; height: number | null }[];
  length: number;
  maxHeight: number | null; // highest known sample
  unknown: number; // samples with no data
}

export function wallHeightsPreview(
  existing: HeightArray,
  g: Grid,
  terraces: TerraceSpec[],
  line: Pt[],
  step = WALL_STEP_M,
  offset = SIDE_OFFSET_M,
): WallPreview {
  const length = lineLength(line);
  const n = Math.max(1, Math.ceil(length / step - 1e-9));
  const chain: number[] = [];
  for (let k = 0; k < n; k++) chain.push(Math.min(k * step, length));
  chain.push(length);
  const designed = terraces.filter((t) => t.role === "designed");
  const samples = chain.map((s) => {
    const a = interpolate(line, Math.max(s - 0.01, 0));
    const b = interpolate(line, Math.min(s + 0.01, length));
    const tx = b[0] - a[0];
    const ty = b[1] - a[1];
    const norm = Math.hypot(tx, ty);
    if (norm < 1e-9) return { chainage: s, height: null };
    const nx = -ty / norm;
    const ny = tx / norm;
    const p = interpolate(line, s);
    const ground = sampleBilinear(existing, g, p[0], p[1]);
    const side = (k: number): number[] => {
      const qx = p[0] + k * offset * nx;
      const qy = p[1] + k * offset * ny;
      const levels = designed.filter((t) => covers(qx, qy, t.ring)).map((t) => t.level_m);
      return levels.length ? levels : Number.isFinite(ground) ? [ground] : [];
    };
    let best: number | null = null;
    for (const l of side(1)) for (const r of side(-1)) best = Math.max(best ?? -Infinity, mm(Math.abs(l - r)));
    return { chainage: s, height: best };
  });
  const known = samples.filter((s) => s.height !== null).map((s) => s.height as number);
  return {
    samples,
    length,
    maxHeight: known.length ? Math.max(...known) : null,
    unknown: samples.length - known.length,
  };
}
