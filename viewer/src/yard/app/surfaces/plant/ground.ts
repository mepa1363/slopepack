// The ground a Plant tool needs: where the pointer lands in the yard, the house frame to snap to and
// the height of the terrain. It matches `ctx.ground` from the app core; until that lands on main the
// surface reads it by shape and says so (`siteNotLoaded`) when it is absent.
import type { AppContext } from "../../surface.ts";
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
export const groundOf = (ctx: AppContext): Ground | null => (ctx as unknown as { ground?: Ground }).ground ?? null;
export const toAbsolute = (g: Ground, p: Pt): Pt => [p[0] + g.origin.e, p[1] + g.origin.n];
export const toLocal = (g: Ground, p: Pt): Pt => [p[0] - g.origin.e, p[1] - g.origin.n];
