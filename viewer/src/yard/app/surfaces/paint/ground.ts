// The ground the Paint surface works on: the app core's `ctx.ground` (APP-03). This file is the one place
// that adapts it. Types only: no runtime imports.
import type { Point } from "../../../../pack.ts";
import type { Terrain } from "../../../../pack.ts";
import type { HeightAt } from "../../../interact/drawn-ops.ts";
import type { AppContext, Ground } from "../../surface.ts";

export type PaintGround = Ground;

export const groundOf = (ctx: AppContext): PaintGround | null => (ctx as { ground?: Ground }).ground ?? null;

/** The EPSG:2955 point under a pointer, or null off the ground. */
export const pickPoint = (g: PaintGround, e: { clientX: number; clientY: number }): Point | null => {
  const p = g.pick(e);
  return p ? [p.east, p.north] : null;
};

/** Ground height (m, CGVD2013) at an EPSG:2955 point from the full-resolution terrain; null off the data. */
export function heightAt2955(g: PaintGround, sample: (t: Terrain, x: number, y: number) => { h: number } | string): HeightAt {
  return (east, north) => {
    const s = sample(g.terrain, east - g.origin.e, north - g.origin.n);
    return typeof s === "string" ? null : s.h + g.origin.h;
  };
}
