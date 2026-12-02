// Path slopes on a design raster. Mirrors grading.path_slopes (the engine value).
import { sampleBilinear, type Grid, type HeightArray } from "./raster.ts";
import type { PathSpec } from "./stamps.ts";

type Pt = [number, number];

export interface PathSlopes {
  long_pct_max: number | null;
  long_pct_mean: number | null;
  cross_pct_max: number | null;
  cross_pct_mean: number | null;
  over_target: boolean | null; // null when nothing could be measured
  over_stretches: [number, number][]; // chainage ranges above max_long_slope_pct
  unknown: number; // samples with no data under them
}

function polylineLength(line: Pt[]): number {
  let L = 0;
  for (let i = 1; i < line.length; i++) L += Math.hypot(line[i][0] - line[i - 1][0], line[i][1] - line[i - 1][1]);
  return L;
}

function along(line: Pt[], s: number): Pt {
  let rest = Math.max(s, 0);
  for (let i = 1; i < line.length; i++) {
    const [ax, ay] = line[i - 1];
    const [bx, by] = line[i];
    const seg = Math.hypot(bx - ax, by - ay);
    if (rest <= seg || i === line.length - 1) {
      const t = seg === 0 ? 0 : Math.min(rest / seg, 1);
      return [ax + t * (bx - ax), ay + t * (by - ay)];
    }
    rest -= seg;
  }
  return line[0];
}

export function pathSlopes(design: HeightArray, g: Grid, spec: PathSpec, step = 0.25): PathSlopes {
  if (!(Number.isFinite(step) && step > 0)) throw new Error("step must be above 0");
  if (spec.line.length < 2 || !(spec.width_m > 0)) throw new Error(`path ${spec.id} needs 2+ points and a width above 0`);
  const maxCross = spec.max_cross_slope_pct ?? 2;
  const length = polylineLength(spec.line);
  const n = Math.max(1, Math.ceil(length / step - 1e-9));
  const chain: number[] = [];
  for (let k = 0; k < n; k++) chain.push(Math.min(k * step, length));
  chain.push(length);
  const half = spec.width_m / 2;
  const zs: number[] = [];
  const cross: number[] = [];
  let unknown = 0;
  for (const s of chain) {
    const p = along(spec.line, s);
    const a = along(spec.line, Math.max(s - 0.01, 0));
    const b = along(spec.line, Math.min(s + 0.01, length));
    const norm = Math.hypot(b[0] - a[0], b[1] - a[1]);
    zs.push(sampleBilinear(design, g, p[0], p[1]));
    let zl = NaN;
    let zr = NaN;
    let off = half;
    if (norm >= 1e-9) {
      const nx = -(b[1] - a[1]) / norm;
      const ny = (b[0] - a[0]) / norm;
      if (spec.regrade) {
        // a regraded ribbon is read inside it; a ribbon too narrow for that falls back to the edges
        const inset = half - g.cell * (Math.abs(nx) + Math.abs(ny));
        off = inset >= g.cell / 2 ? inset : half;
      }
      zl = sampleBilinear(design, g, p[0] + off * nx, p[1] + off * ny);
      zr = sampleBilinear(design, g, p[0] - off * nx, p[1] - off * ny);
    }
    if (Number.isFinite(zl) && Number.isFinite(zr)) cross.push((Math.abs(zl - zr) / (2 * off)) * 100);
    else unknown++;
    if (!Number.isFinite(zs[zs.length - 1])) unknown++;
  }
  const longs: number[] = [];
  const stretches: [number, number][] = [];
  for (let k = 1; k < chain.length; k++) {
    const ds = chain[k] - chain[k - 1];
    if (ds <= 1e-9 || !Number.isFinite(zs[k]) || !Number.isFinite(zs[k - 1])) continue;
    const slope = (Math.abs(zs[k] - zs[k - 1]) / ds) * 100;
    longs.push(slope);
    if (spec.max_long_slope_pct != null && slope > spec.max_long_slope_pct + 1e-9) {
      const last = stretches[stretches.length - 1];
      if (last && Math.abs(last[1] - chain[k - 1]) < 1e-9) last[1] = chain[k];
      else stretches.push([chain[k - 1], chain[k]]);
    }
  }
  if (!cross.length || !longs.length)
    return { long_pct_max: null, long_pct_mean: null, cross_pct_max: null, cross_pct_mean: null, over_target: null, over_stretches: [], unknown };
  const sum = (v: number[]) => v.reduce((a, b) => a + b, 0);
  return {
    long_pct_max: Math.max(...longs),
    long_pct_mean: sum(longs) / longs.length,
    cross_pct_max: Math.max(...cross),
    cross_pct_mean: sum(cross) / cross.length,
    over_target: Math.max(...cross) > maxCross + 1e-9 || stretches.length > 0 ? true : unknown > 0 ? null : false,
    over_stretches: stretches,
    unknown,
  };
}
