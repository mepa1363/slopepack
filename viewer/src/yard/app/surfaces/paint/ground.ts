// The ground the Paint surface works on. The app core publishes it as `ctx.ground` (a ray to ground pick,
// the terrain and the camera). This file is the one place that reads it, so the surface depends on a
// small shape of its own. Types only: no runtime imports.
import type { Camera } from "three/webgpu";
import type { Point, Terrain } from "../../../../pack.ts";
import type { GpuTerrain } from "../../../render/terrain.ts";
import type { HeightAt } from "../../../interact/drawn-ops.ts";
import type { AppContext } from "../../surface.ts";

export interface PaintGround {
  terrain: Terrain;
  gpuTerrain: GpuTerrain;
  camera: Camera;
  /** What the camera looks at, in pack-local scene metres (x east, z minus north); the grass disk centres on it. */
  target?: { x: number; z: number };
  /** Pack origin in EPSG:2955 (east, north) and its height (m, CGVD2013); `terrain` is relative to it. */
  origin: { e: number; n: number; h: number };
  /** The ground point under a pointer event, EPSG:2955 metres; null when the ray misses the ground. */
  pick(e: PointerEvent): Point | null;
}

/** The only line to change when the app core's `ctx.ground` lands. */
export const groundOf = (ctx: AppContext): PaintGround | null =>
  (ctx as { ground?: PaintGround }).ground ?? null;

/** Ground height (m, CGVD2013) at an EPSG:2955 point from the full-resolution terrain; null off the data. */
export function heightAt2955(g: PaintGround, sample: (t: Terrain, x: number, y: number) => { h: number } | string): HeightAt {
  return (east, north) => {
    const s = sample(g.terrain, east - g.origin.e, north - g.origin.n);
    return typeof s === "string" ? null : s.h + g.origin.h;
  };
}
