// Preview cut and fill: the prism sum over designed cells. Mirrors grading.cut_fill_design
// (the engine value, which adds the 2-sigma low-high range). Previews carry no range.
import type { Grid, HeightArray } from "./raster.ts";
import { ROLE_CONCEPT, ROLE_DESIGNED } from "./stamps.ts";

export interface PrismCutFill {
  cut: number | null; // m3, bank volume; null = unknown (see reason), as the engine says
  fill: number | null;
  reason: string | null;
  cutArea: number; // m2
  fillArea: number;
  conceptCells: number; // excluded from every check
}

export function prismCutFill(
  existing: HeightArray,
  design: HeightArray,
  role: Uint8Array,
  g: Grid,
  daylit: boolean[],
): PrismCutFill {
  const area = g.cell * g.cell;
  let cut = 0;
  let fill = 0;
  let cutCells = 0;
  let fillCells = 0;
  let conceptCells = 0;
  let noData = 0;
  for (let i = 0; i < role.length; i++) {
    if (role[i] === ROLE_CONCEPT) conceptCells++;
    if (role[i] !== ROLE_DESIGNED) continue;
    const dz = existing[i] - design[i];
    if (!Number.isFinite(dz)) {
      noData++;
      continue;
    }
    if (dz > 0) {
      cut += dz;
      cutCells++;
    } else if (dz < 0) {
      fill -= dz;
      fillCells++;
    }
  }
  const base = { cutArea: cutCells * area, fillArea: fillCells * area, conceptCells };
  if (!daylit.every(Boolean))
    return { cut: null, fill: null, reason: "a batter does not reach the existing ground inside the grid", ...base };
  if (noData)
    return { cut: null, fill: null, reason: `${(noData * area).toFixed(2)} m2 of the design is outside the DEM or has no data`, ...base };
  // as grading.cut_fill_design: with no designed cell, concept ground is the reason there is nothing to count
  const designedCells = role.reduce((n, r) => n + (r === ROLE_DESIGNED ? 1 : 0), 0);
  const reason = designedCells === 0 && conceptCells > 0 ? `concept: ${conceptCells} cells are concept ground and excluded from checks` : null;
  return { cut: cut * area, fill: fill * area, reason, ...base };
}
