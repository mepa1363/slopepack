// The ground a tool needs, as this surface sees it: an adapter over the app's `ctx.ground` (APP-03).
// Heights come from the full-resolution terrain (bilinear, `heightAt`); a cell with no data is 0 here and
// only draws a flat spot. The house frame and snap edges are not on `ctx.ground` yet: with none, snapping
// uses a grid aligned to north and no edge snap, and the map of sun needs `sun` inputs that are absent.
import type { AppContext } from "../../surface.ts";
import { heightAt } from "../../../interact/measure.ts";
import type { HouseFrame, Pt } from "../../../interact/snap.ts";

export interface Ground {
  /** EPSG:2955 position of the local origin (metres). Local x = east - e, local y = north - n. */
  origin: { e: number; n: number };
  frame: HouseFrame | null;
  segments: [Pt, Pt][];
  /** Terrain height at local (x, y). */
  height(x: number, y: number): number;
  /** The yard point under the pointer in local metres, or null when it misses the ground. */
  pick(e: PointerEvent): Pt | null;
}
const cache = new WeakMap<object, Ground>();
export function groundOf(ctx: AppContext): Ground {
  let g = cache.get(ctx.ground);
  if (!g) {
    const base = ctx.ground;
    g = {
      origin: { e: base.origin.e, n: base.origin.n },
      frame: null,
      segments: [],
      height(x, y) { const h = heightAt(base.terrain, x, y); return typeof h === "object" ? h.h : 0; },
      pick(e) { const p = base.pick(e); return p ? [p.x, p.y] : null; },
    };
    cache.set(ctx.ground, g);
  }
  return g;
}
export const toAbsolute = (g: Ground, p: Pt): Pt => [p[0] + g.origin.e, p[1] + g.origin.n];
export const toLocal = (g: Ground, p: Pt): Pt => [p[0] - g.origin.e, p[1] - g.origin.n];
