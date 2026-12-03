// One global wind field (spec §8.1, M5-05), shared by grass, shrubs and trees so they sway together.
// A pure function of position and time: no randomness, so a test can state exact values. wind-node.ts
// is the same formula in TSL for the GPU; keep the two in step.
// The GPU copy bakes in WIND_DEFAULT (only `strength` is a uniform): tuning other params here does not move it.

export interface WindParams {
  /** Peak horizontal offset scale, metres at full height factor. 0 = no wind. */
  strength: number;
  /** Direction in the ground plane (x east, z south as in the scene); normalised on use. */
  dirX: number;
  dirZ: number;
  /** Two travelling waves: wave number (rad/m), angular speed (rad/ms) and amplitude. */
  k1: number; w1: number; a1: number;
  k2: number; w2: number; a2: number;
}

export const WIND_DEFAULT: WindParams = {
  strength: 0.12, dirX: 0.8, dirZ: 0.6, k1: 0.45, w1: 0.0021, a1: 0.7, k2: 1.3, w2: 0.0037, a2: 0.3,
};

/** Horizontal offset factor [dx, dz] at ground position (x, z) at loop time tMs. */
export function windAt(x: number, z: number, tMs: number, p: WindParams): [number, number] {
  if (p.strength === 0) return [0, 0];
  const n = Math.hypot(p.dirX, p.dirZ) || 1;
  const dx = p.dirX / n, dz = p.dirZ / n;
  const u = x * dx + z * dz;
  const s = p.a1 * Math.sin(p.k1 * u - p.w1 * tMs) + p.a2 * Math.sin(p.k2 * u - p.w2 * tMs);
  return [p.strength * s * dx, p.strength * s * dz];
}
