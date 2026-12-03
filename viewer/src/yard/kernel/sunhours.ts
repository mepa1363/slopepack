// Sun-hours map (spec §6.3 sun, M4-10). Pure maths over a raster, run in the kernel worker: for each
// cell, the hours of direct sun on one day, counted in 15-minute steps. Occluders are the terrain, the
// house prisms and the tree crowns. Crowns are treated as opaque, which shades more than a real leafy
// crown lets through; the method text must say so. It imports suncalc directly (not render/sun.ts) so the
// worker does not pull in three.js. Local metres from the pack origin, like raster.ts.
import { getPosition } from "suncalc";
import { pointInRing, type Grid } from "./raster.ts";

export const SUN_STEP_MIN = 15;
/**
 * Each 15-minute step is sampled at its middle and 5 minutes either side, and counts the lit share of
 * the three. Sampling only the middle can be up to 7.5 minutes off at each end of the day, which on
 * 2026-06-21 in Calgary was 16 minutes against the NOAA day length.
 */
export const SUB_SAMPLE_MIN = 5;
/**
 * The sun counts as up when the APPARENT altitude of its centre is above this. NOAA sunrise uses a
 * geometric altitude of -0.833 degrees = refraction 0.567 + half the disc 0.267, so the matching
 * apparent-centre altitude is -0.267 degrees.
 */
export const SUNRISE_APPARENT_DEG = -0.2667;
/** Sun-hours need (hours of direct sun a day) for each plant need. Default data, not a rule: confirm with a nursery. */
export const FULL_SUN_H = 6;
export const PART_SUN_H = 3;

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

/** Terrain, raised to a house's roof height inside its footprint (cell centres). */
export function buildSurface(g: SunGrid, houses: House[]): Float32Array {
  const s = Float32Array.from(g.z);
  for (const h of houses) {
    for (let r = 0; r < g.ny; r++) {
      for (let c = 0; c < g.nx; c++) {
        const x = g.x0 + (c + 0.5) * g.cell, y = g.yTop - (r + 0.5) * g.cell;
        if (pointInRing(x, y, h.ring) && h.top > s[r * g.nx + c]) s[r * g.nx + c] = h.top;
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

/** True when the ray from (x, y, z0) toward the sun meets the surface or a crown. The cell's own height is z0. */
export function shadedAt(g: SunGrid, surface: Float32Array, x: number, y: number, z0: number, sun: SunVector, crowns: Crown[]): boolean {
  if (sun.up <= 0) return true;
  for (const c of crowns) if (hitsCrown(c, x, y, z0, sun)) return true;
  const horiz = Math.hypot(sun.east, sun.north);
  if (horiz < 1e-9) return false;
  const rise = sun.up / horiz, step = g.cell / 2;
  let top = -Infinity;
  for (const v of surface) if (Number.isFinite(v) && v > top) top = v;
  for (let d = step; ; d += step) {
    const rayZ = z0 + d * rise;
    if (rayZ > top) return false;
    const px = x + d * sun.east / horiz, py = y + d * sun.north / horiz;
    const col = Math.floor((px - g.x0) / g.cell), row = Math.floor((g.yTop - py) / g.cell);
    if (col < 0 || col >= g.nx || row < 0 || row >= g.ny) return false; // left the raster: nothing known beyond
    const h = surface[row * g.nx + col];
    if (Number.isFinite(h) && h > rayZ + 1e-9) return true;
  }
}

/** Hours of direct sun per cell. A cell with no height (NaN) has no sun-hours (NaN), never a guess. */
export function sunHours(g: SunGrid, surface: Float32Array, lat: number, lon: number, instants: number[], crowns: Crown[], stepMin = SUN_STEP_MIN): Float32Array {
  const out = new Float32Array(g.nx * g.ny);
  const sub = SUB_SAMPLE_MIN * 60e3;
  const suns = instants.flatMap(t => [t - sub, t, t + sub]).map(t => sunVector(t, lat, lon)).filter(s => s.altitudeDeg > SUNRISE_APPARENT_DEG);
  for (let r = 0; r < g.ny; r++) {
    for (let c = 0; c < g.nx; c++) {
      const i = r * g.nx + c, z0 = g.z[i];
      if (!Number.isFinite(z0)) { out[i] = NaN; continue; }
      const x = g.x0 + (c + 0.5) * g.cell, y = g.yTop - (r + 0.5) * g.cell;
      let lit = 0;
      for (const s of suns) if (!shadedAt(g, surface, x, y, z0, s, crowns)) lit++;
      out[i] = lit * stepMin / 60 / 3;
    }
  }
  return out;
}

export type FitStatus = "pass" | "warning" | "unknown";
/** Does a spot's sun-hours suit a plant's sun need? No hours is `unknown`, never a pass. Status `inferred` (a model of the sun, not a measurement). */
export function sunFit(hours: number | null | undefined, need: "full" | "part" | "shade"): { status: FitStatus; hours: number | null } {
  if (hours == null || !Number.isFinite(hours)) return { status: "unknown", hours: null };
  const ok = need === "full" ? hours >= FULL_SUN_H : need === "part" ? hours >= PART_SUN_H : true;
  return { status: ok ? "pass" : "warning", hours };
}
