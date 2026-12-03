// Plain data helpers on the app's ground (no three.js, so node can test them).
import type { Pack, Terrain } from "../../pack.ts";
import type { HeightAt } from "../interact/drawn-ops.ts";
import type { Ground } from "./surface.ts";

/** The DEM's vertical sigma (m): the worst sigma_v_m among its status classes (measured, inferred); null when none is stated. */
export function groundSigma(pack: Pick<Pack, "provenance">): number | null {
  const values = Object.values(pack.provenance["dem"] ?? {}).map((p) => p.sigma_v_m).filter((v): v is number => typeof v === "number" && Number.isFinite(v));
  return values.length ? Math.max(...values) : null;
}

/** Ground height (m, CGVD2013) at an EPSG:2955 point from the full-resolution terrain; null off the data. */
export function heightAtProjected(g: Pick<Ground, "terrain" | "origin">, sample: (t: Terrain, x: number, y: number) => { h: number } | string): HeightAt {
  return (east, north) => {
    const s = sample(g.terrain, east - g.origin.e, north - g.origin.n);
    return typeof s === "string" ? null : s.h + g.origin.h;
  };
}
