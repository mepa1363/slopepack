// The Shape ghost's numbers: the existing ground and the stamps in, the design surface, volumes and wall
// heights out. Mirrors steps/check._stamp_option (the authority): volumes come from the designed stamps only,
// concept ground is drawn but feeds no check and its cells are counted on their own. A preview carries no
// range and never says pass or fail; the engine's checks.json replaces it.
import type { Terrain } from "../../pack.ts";
import { prismCutFill } from "./cutfill.ts";
import { cellCentre, type Grid } from "./raster.ts";
import { rasterizeStamps, ROLE_CONCEPT, type BermSpec, type StampSpec, type TerraceSpec } from "./stamps.ts";
import { wallHeightsPreview, type WallPreview } from "./walls.ts";

/** The terrain's grid. Terrain x0, y0 are cell centres; Grid edges are half a cell out. */
export function terrainGrid(t: Pick<Terrain, "x0" | "y0" | "cell" | "width" | "height">): Grid {
  return { x0: t.x0 - t.cell / 2, yTop: t.y0 + t.cell / 2, cell: t.cell, nx: t.width, ny: t.height };
}

/** Absolute (CGVD2013) heights in float64, NaN where the terrain has no data (status 0 or not finite). */
export function absoluteGround(t: Pick<Terrain, "z" | "status">, h0: number): Float64Array {
  const out = new Float64Array(t.z.length);
  for (let i = 0; i < out.length; i++) out[i] = t.status[i] === 0 || !Number.isFinite(t.z[i]!) ? NaN : t.z[i]! + h0;
  return out;
}

const isTerrace = (s: StampSpec): s is TerraceSpec => "ring" in s;

/** True when a pad's corner lies past the DEM grid: its volume would be a partial total (check._off_grid). */
export function offGrid(specs: readonly StampSpec[], g: Grid): boolean {
  const x1 = g.x0 + g.nx * g.cell, y0 = g.yTop - g.ny * g.cell;
  return specs.some((s) => isTerrace(s) && s.ring.some(([x, y]) => !(g.x0 <= x && x <= x1 && y0 <= y && y <= g.yTop)));
}

export interface GradePreview {
  /** The drawn surface, absolute metres, with every stamp (concept brushes included). */
  design: Float64Array;
  role: Uint8Array;
  cut: number | null;
  fill: number | null;
  reason: string | null;
  conceptCells: number;
  conceptAreaM2: number;
  /** Per wall edge `<terrace id>:e<i>`: the preview height along it. */
  walls: Map<string, WallPreview>;
}

export const OFF_GRID_REASON = "a stamp reaches past the DEM, so its volume is not known";

export function gradePreview(input: { existing: Float64Array; grid: Grid; specs: StampSpec[] }): GradePreview {
  const { existing, grid, specs } = input;
  const designed = specs.filter((s) => s.role === "designed");
  const full = rasterizeStamps(existing, grid, specs);
  const only = designed.length === specs.length ? full : rasterizeStamps(existing, grid, designed);
  let conceptCells = 0;
  for (let i = 0; i < full.role.length; i++) if (full.role[i] === ROLE_CONCEPT) conceptCells++;
  let cut: number | null, fill: number | null, reason: string | null;
  if (offGrid(designed, grid)) {
    cut = fill = null;
    reason = OFF_GRID_REASON;
  } else {
    const v = prismCutFill(existing, only.design, only.role, grid, only.daylit);
    ({ cut, fill, reason } = v);
    if (conceptCells && reason === null) reason = `concept: ${conceptCells} cells are concept ground and excluded from checks`;
  }
  const terraces = designed.filter(isTerrace);
  const walls = new Map<string, WallPreview>();
  for (const t of terraces)
    for (let i = 0; i < t.ring.length; i++)
      if ((t.edges ?? "w".repeat(t.ring.length))[i] === "w")
        walls.set(`${t.id}:e${i}`, wallHeightsPreview(existing, grid, terraces, [t.ring[i]!, t.ring[(i + 1) % t.ring.length]!]));
  return { design: full.design, role: full.role, cut, fill, reason, conceptCells, conceptAreaM2: conceptCells * grid.cell * grid.cell, walls };
}

/** `out = from + (to - from) * t`, NaN-safe (a cell with no data stays NaN). */
export function blendHeights(from: ArrayLike<number>, to: ArrayLike<number>, t: number, out: Float32Array | Float64Array): void {
  for (let i = 0; i < out.length; i++) out[i] = t >= 1 ? to[i]! : from[i]! + (to[i]! - from[i]!) * t;
}

export type { BermSpec, TerraceSpec };
export { cellCentre };
