// Grading stamps rasterised onto a height grid. Mirrors src/slopepack/grading.py (the authority).
// Preview only: the engine value replaces anything computed here.
import { cellCentre, pointInRing, type Grid, type HeightArray } from "./raster.ts";

export type Role = "designed" | "concept";
export const ROLE_INHERITED = 0;
export const ROLE_DESIGNED = 1;
export const ROLE_CONCEPT = 2;

export interface TerraceSpec {
  id: string;
  ring: [number, number][];
  level_m: number;
  role: Role;
}

export interface Rasterized {
  design: Float64Array; // always float64: an absolute level (~1050 m) loses mm in float32
  role: Uint8Array; // 0 inherited, 1 designed, 2 concept
  owner: Int32Array; // index of the stamp that set the cell, or -1
}

export function rasterizeStamps(existing: HeightArray, g: Grid, specs: TerraceSpec[]): Rasterized {
  for (const sp of specs)
    if (sp.ring.length < 3 || !Number.isFinite(sp.level_m))
      throw new Error(`stamp ${sp.id} needs a ring of 3+ points and a finite level_m`);
  if (existing.length !== g.nx * g.ny) throw new Error("existing does not match the grid");
  const design = Float64Array.from(existing); // existing and level_m share one vertical reference
  const role = new Uint8Array(existing.length);
  const owner = new Int32Array(existing.length).fill(-1);
  // concept goes last (spec 5.2): it overwrites designed cells under it and relabels them
  // `concept`; within a role, document order, last wins.
  const order = specs
    .map((_, i) => i)
    .sort((a, b) => Number(specs[a].role === "concept") - Number(specs[b].role === "concept") || a - b);
  for (const index of order) {
    const spec = specs[index];
    for (let r = 0; r < g.ny; r++)
      for (let c = 0; c < g.nx; c++) {
        const [x, y] = cellCentre(g, r, c);
        if (!pointInRing(x, y, spec.ring)) continue;
        const i = r * g.nx + c;
        design[i] = spec.level_m;
        role[i] = spec.role === "concept" ? ROLE_CONCEPT : ROLE_DESIGNED;
        owner[i] = index;
      }
  }
  return { design, role, owner };
}
