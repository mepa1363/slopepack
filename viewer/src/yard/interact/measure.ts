// M2-08: point-to-point distance, height difference and slope, read from the full-resolution
// Terrain (never the render mesh or the decimated CPU mirror). Numbers carry their uncertainty;
// anything the data cannot support is `unknown` with a reason (CLAUDE.md: no guessing).
import type { Terrain } from "../../pack.ts";

/** East and north in the pack's local frame (metres from the pack origin, as Terrain.x0/y0). */
export interface Pt { x: number; y: number }

export type HeightBasis = "measured" | "inferred";
export type Measurement =
  | {
    status: "ok"; horizontalM: number; deltaHM: number; slopePct: number;
    sigmaDeltaHM: number; sigmaSlopePct: number;
    /** Each end's basis and its own sigma_v (an interpolated cell is less certain than a measured one). */
    fromBasis: HeightBasis; toBasis: HeightBasis; sigmaFromM: number; sigmaToM: number;
    /** Heights relative to the pack origin (add origin.h for an elevation). */
    fromRelH: number; toRelH: number;
    /** "inferred" when either end rests on an interpolated cell: show it as inferred. */
    basis: HeightBasis;
  }
  | { status: "unknown"; reason: string };

const EDGE_TOLERANCE = 1e-6; // cells; a float32 pick on the edge may land a hair outside
type Sample = { h: number; basis: HeightBasis } | "outside" | "no-data";

/** Bilinear ground height at (east, north), with the weakest basis of the cells it used. */
export function heightAt(t: Terrain, x: number, y: number): Sample {
  let fx = (x - t.x0) / t.cell, fr = (t.y0 - y) / t.cell; // row 0 is the northern edge
  const maxC = t.width - 1, maxR = t.height - 1;
  if (!(fx >= -EDGE_TOLERANCE && fr >= -EDGE_TOLERANCE && fx <= maxC + EDGE_TOLERANCE && fr <= maxR + EDGE_TOLERANCE)) return "outside";
  fx = Math.min(maxC, Math.max(0, fx)); fr = Math.min(maxR, Math.max(0, fr));
  const c0 = Math.min(Math.floor(fx), t.width - 2), r0 = Math.min(Math.floor(fr), t.height - 2);
  const tx = fx - c0, ty = fr - r0;
  let sum = 0, basis: HeightBasis = "measured";
  for (const [dr, dc, w] of [[0, 0, (1 - tx) * (1 - ty)], [0, 1, tx * (1 - ty)], [1, 0, (1 - tx) * ty], [1, 1, tx * ty]] as const) {
    if (w === 0) continue;
    const i = (r0 + dr) * t.width + c0 + dc;
    const z = t.z[i];
    if (t.status[i] === 0 || !Number.isFinite(z)) return "no-data";
    if (t.status[i] === 2) basis = "inferred";
    sum += w * z;
  }
  return { h: sum, basis };
}

const unknown = (reason: string): Measurement => ({ status: "unknown", reason });
const problem = (s: Sample, name: string): string | null =>
  s === "outside" ? `Point ${name} is outside the terrain.` : s === "no-data" ? `Point ${name} is on a cell with no height data.` : null;

/** The ground layer's sigma_v_m (provenance), or a lookup by cell basis; null means not recorded. */
export type SigmaV = number | null | ((basis: HeightBasis) => number | null);
const validSigma = (s: number | null): s is number => s !== null && Number.isFinite(s) && s > 0;

export function measure(t: Terrain, a: Pt, b: Pt, sigmaV: SigmaV): Measurement {
  const sa = heightAt(t, a.x, a.y), sb = heightAt(t, b.x, b.y);
  const bad = problem(sa, "A") ?? problem(sb, "B");
  if (bad) return unknown(bad);
  if (typeof sa === "string" || typeof sb === "string") return unknown("No height data.");
  const sigmaFor = (basis: HeightBasis): number | null => (typeof sigmaV === "function" ? sigmaV(basis) : sigmaV);
  const sigmaFromM = sigmaFor(sa.basis), sigmaToM = sigmaFor(sb.basis);
  if (!validSigma(sigmaFromM) || !validSigma(sigmaToM)) {
    const basis = !validSigma(sigmaFromM) ? sa.basis : sb.basis;
    return unknown(typeof sigmaV === "function"
      ? `The ground layer has no recorded vertical uncertainty for ${basis} cells.`
      : "The ground layer has no recorded vertical uncertainty.");
  }
  const horizontalM = Math.hypot(b.x - a.x, b.y - a.y);
  if (horizontalM === 0) return unknown("The two points are the same place, so there is no slope.");
  const deltaHM = sb.h - sa.h;
  const sigmaDeltaHM = Math.sqrt(sigmaFromM ** 2 + sigmaToM ** 2);
  const slopePct = (Math.abs(deltaHM) / horizontalM) * 100, sigmaSlopePct = (sigmaDeltaHM / horizontalM) * 100;
  if (sigmaSlopePct > Math.max(slopePct, 100)) {
    return unknown(`The points are too close for the ground's uncertainty: slope would be ${slopePct.toFixed(0)} % ± ${sigmaSlopePct.toFixed(0)} %.`);
  }
  return {
    status: "ok", horizontalM, deltaHM, slopePct, sigmaDeltaHM, sigmaSlopePct,
    fromRelH: sa.h, toRelH: sb.h, fromBasis: sa.basis, toBasis: sb.basis, sigmaFromM, sigmaToM, basis: sa.basis === "inferred" || sb.basis === "inferred" ? "inferred" : "measured",
  };
}
