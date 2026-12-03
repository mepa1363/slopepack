// Sun-hours map (spec §6.3 sun, M4-10). Pure maths over a raster, run in the kernel worker: for each
// cell, the hours of direct sun on one day, counted in 15-minute steps. Occluders are the terrain, the
// house prisms and the tree crowns. Crowns are treated as opaque, which shades more than a real leafy
// crown lets through; the method text must say so. It imports suncalc directly (not render/sun.ts) so the
// worker does not pull in three.js. Local metres from the pack origin, like raster.ts.
import { getPosition } from "suncalc";
import { pointInRing, type Grid } from "./raster.ts";

export const SUN_STEP_MIN = 15;
/**
 * Each step is split in SUB_SAMPLES for the "is the sun up" test, because sampling only the middle can be
 * up to 7.5 minutes off at each end of the day (16 minutes against NOAA on 2026-06-21 in Calgary). The
 * shade test runs once per step, at the middle (or the first sub-sample that is up).
 */
export const SUB_SAMPLES = 3;
/**
 * The sun counts as up when the APPARENT altitude of its centre is above this. NOAA sunrise uses a
 * geometric altitude of -0.833 degrees = refraction 0.567 + half the disc 0.267, so the matching
 * apparent-centre altitude is -0.267 degrees.
 */
export const SUNRISE_APPARENT_DEG = -0.2667;
/** Sun-hours need (hours of direct sun a day) for each plant need. Default data, not a rule: confirm with a nursery. */
export const FULL_SUN_H = 6;
export const PART_SUN_H = 3;
export const PART_SUN_MAX_H = 8;

export interface SunGrid extends Grid { z: Float32Array }
export interface House { ring: [number, number][]; /** Roof height, same datum as the terrain. */ top: number }
/** A tree crown as an ellipsoid: horizontal radius rh, vertical radius rv, centre height zc. */
export interface Crown { x: number; y: number; zc: number; rh: number; rv: number }
export interface SunVector { east: number; north: number; up: number; altitudeDeg: number }

/** Midpoints of each `stepMin` step in [startMs, endMs). */
export function sunInstants(startMs: number, endMs: number, stepMin = SUN_STEP_MIN): number[] {
  const step = stepMin * 60e3, out: number[] = [];
  for (let t = startMs; t + step <= endMs + 1e-6; t += step) out.push(t + step / 2);
  return out;
}

export function sunVector(whenMs: number, lat: number, lon: number): SunVector {
  const { altitude, azimuth } = getPosition(new Date(whenMs), lat, lon); // degrees, azimuth clockwise from north
  const alt = altitude * Math.PI / 180, az = azimuth * Math.PI / 180;
  return { east: Math.sin(az) * Math.cos(alt), north: Math.cos(az) * Math.cos(alt), up: Math.sin(alt), altitudeDeg: altitude };
}

/** Terrain, raised to a house's roof height inside its footprint (cell centres). A cell with no terrain height under a house still gets the roof. */
export function buildSurface(g: SunGrid, houses: House[]): Float32Array {
  const s = Float32Array.from(g.z);
  for (const h of houses) {
    for (let r = 0; r < g.ny; r++) {
      for (let c = 0; c < g.nx; c++) {
        const x = g.x0 + (c + 0.5) * g.cell, y = g.yTop - (r + 0.5) * g.cell;
        if (pointInRing(x, y, h.ring) && !(s[r * g.nx + c] >= h.top)) s[r * g.nx + c] = h.top;
      }
    }
  }
  return s;
}

function hitsCrown(c: Crown, x: number, y: number, z: number, s: SunVector): boolean {
  const ox = (x - c.x) / c.rh, oy = (y - c.y) / c.rh, oz = (z - c.zc) / c.rv;
  const dx = s.east / c.rh, dy = s.north / c.rh, dz = s.up / c.rv;
  const a = dx * dx + dy * dy + dz * dz, b = 2 * (ox * dx + oy * dy + oz * dz), k = ox * ox + oy * oy + oz * oz - 1;
  const disc = b * b - 4 * a * k;
  if (disc < 0) return false;
  return (-b + Math.sqrt(disc)) / (2 * a) > 0; // the far root is ahead of the cell
}

/** What a ray toward the sun hits. `unknown`: it left the raster, or crossed a cell with no height, while still below the highest surface. */
export type RayState = "lit" | "shaded" | "unknown";
const MIN_UP = Math.sin(0.05 * Math.PI / 180); // the sun centre within 0.05 degrees of the horizon is treated as at 0.05

export function surfaceTop(surface: Float32Array): number {
  let top = -Infinity;
  for (const v of surface) if (Number.isFinite(v) && v > top) top = v;
  return top;
}

/**
 * The ray from (x, y, z0) toward the sun. A cell's height is compared with the ray height at the cell
 * CENTRE projected on the sun's azimuth, so ground that rises toward the sun at less than the sun's slope
 * is lit. `top` is `surfaceTop(surface)`, computed once by the caller.
 */
export function rayState(g: SunGrid, surface: Float32Array, top: number, x: number, y: number, z0: number, sun: SunVector, crowns: Crown[]): RayState {
  const up = Math.max(sun.up, MIN_UP);
  for (const c of crowns) if (hitsCrown(c, x, y, z0, { ...sun, up })) return "shaded";
  const horiz = Math.hypot(sun.east, sun.north);
  if (horiz < 1e-9) return "lit";
  const ex = sun.east / horiz, ny = sun.north / horiz, rise = up / horiz, step = g.cell / 2;
  for (let d = step; ; d += step) {
    if (z0 + d * rise > top) return "lit";
    const px = x + d * ex, py = y + d * ny;
    const col = Math.floor((px - g.x0) / g.cell), row = Math.floor((g.yTop - py) / g.cell);
    if (col < 0 || col >= g.nx || row < 0 || row >= g.ny) return "unknown";
    const h = surface[row * g.nx + col];
    if (!Number.isFinite(h)) return "unknown";
    const cx = g.x0 + (col + 0.5) * g.cell, cy = g.yTop - (row + 0.5) * g.cell;
    const dProj = (cx - x) * ex + (cy - y) * ny;
    if (dProj > 0 && h > z0 + dProj * rise + 1e-9) return "shaded";
  }
}

/** Boolean form for callers that only ask "is it in shadow" (an unknown ray is not called shaded). */
export const shadedAt = (g: SunGrid, surface: Float32Array, x: number, y: number, z0: number, sun: SunVector, crowns: Crown[]): RayState =>
  rayState(g, surface, surfaceTop(surface), x, y, z0, sun, crowns);

export interface SunHoursResult {
  /** Hours counting every unknown ray as shaded. */
  low: Float32Array;
  /** Hours counting every unknown ray as lit. */
  high: Float32Array;
}

/**
 * Hours of direct sun per cell as a low-high pair. A cell with no height, or under a roof, has NaN (not
 * known), never a number. The two bounds differ only where a ray left the raster or hit missing data
 * while still below the highest surface.
 */
export function sunHours(g: SunGrid, surface: Float32Array, lat: number, lon: number, instants: number[], crowns: Crown[], stepMin = SUN_STEP_MIN): SunHoursResult {
  const n = g.nx * g.ny, low = new Float32Array(n), high = new Float32Array(n);
  const sub = (stepMin * 60e3) / SUB_SAMPLES;
  const steps = instants.map(t => {
    const subs = [-1, 0, 1].map(k => sunVector(t + k * sub, lat, lon)).filter(s => s.altitudeDeg > SUNRISE_APPARENT_DEG);
    const mid = subs.find(s => s.altitudeDeg > SUNRISE_APPARENT_DEG);
    return { up: subs.length, shadeSun: mid };
  }).filter(s => s.up > 0 && s.shadeSun);
  const top = surfaceTop(surface);
  for (let r = 0; r < g.ny; r++) {
    for (let c = 0; c < g.nx; c++) {
      const i = r * g.nx + c, z0 = g.z[i];
      if (!Number.isFinite(z0) || surface[i] > z0 + 1e-6) { low[i] = NaN; high[i] = NaN; continue; }
      const x = g.x0 + (c + 0.5) * g.cell, y = g.yTop - (r + 0.5) * g.cell;
      let lit = 0, unknown = 0;
      for (const s of steps) {
        const state = rayState(g, surface, top, x, y, z0, s.shadeSun!, crowns);
        if (state === "lit") lit += s.up; else if (state === "unknown") unknown += s.up;
      }
      const hours = stepMin / 60 / SUB_SAMPLES;
      low[i] = lit * hours; high[i] = (lit + unknown) * hours;
    }
  }
  return { low, high };
}

/** Both bounds in one buffer (low then high), the shape that crosses the worker boundary by transfer. */
export const packHours = (r: SunHoursResult): Float32Array => { const o = new Float32Array(r.low.length * 2); o.set(r.low); o.set(r.high, r.low.length); return o; };
export const unpackHours = (a: Float32Array): SunHoursResult => ({ low: a.subarray(0, a.length / 2), high: a.subarray(a.length / 2) });

/** Provenance of every sun-hours number (CLAUDE.md): a model of the sun, not a measurement. */
export const SUN_HOURS_PROVENANCE = {
  source: "suncalc 2.1.4; terrain, house and tree crowns from the pack",
  method: "direct-sun hours in 15-minute steps; crowns opaque; rays leaving the raster are unknown",
  status: "inferred" as const,
  /** About 5 minutes of sunrise/sunset edge per end, in hours. A stated floor: model error is on top. */
  sigma_h: 0.1,
};

export type FitStatus = "pass" | "warning" | "unknown";
/** Acceptable hours of direct sun for each plant need. Default data, not a rule: confirm with a nursery. */
export const SUN_RANGE_H: Record<"full" | "part" | "shade", [number, number]> = {
  full: [FULL_SUN_H, Infinity], part: [PART_SUN_H, PART_SUN_MAX_H], shade: [0, PART_SUN_H],
};

/**
 * Does a spot's sun-hours range suit a plant's sun need? `pass` only when the whole low-high range is
 * inside the acceptable hours; `warning` when it is entirely outside; otherwise (or with no hours) `unknown`.
 */
export function sunFit(low: number | null | undefined, high: number | null | undefined, need: "full" | "part" | "shade"): { status: FitStatus; low: number | null; high: number | null } {
  if (low == null || high == null || !Number.isFinite(low) || !Number.isFinite(high) || low > high) return { status: "unknown", low: null, high: null };
  const [min, max] = SUN_RANGE_H[need];
  const status: FitStatus = low >= min && high <= max ? "pass" : high < min || low > max ? "warning" : "unknown";
  return { status, low, high };
}
