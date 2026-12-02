// Preview cut and fill: the prism sum over designed cells. Mirrors grading.cut_fill_design
// (the engine value, which adds the 2-sigma low-high range). Previews carry no range.
import type { Grid, HeightArray } from "./raster.ts";
import { ROLE_CONCEPT, ROLE_DESIGNED } from "./stamps.ts";

export interface PrismCutFill {
  cut: number; // m3, bank volume
  fill: number;
  cutArea: number; // m2
  fillArea: number;
  conceptCells: number; // excluded from every check
}

export function prismCutFill(existing: HeightArray, design: HeightArray, role: Uint8Array, g: Grid): PrismCutFill {
  const area = g.cell * g.cell;
  let cut = 0;
  let fill = 0;
  let cutCells = 0;
  let fillCells = 0;
  let conceptCells = 0;
  for (let i = 0; i < role.length; i++) {
    if (role[i] === ROLE_CONCEPT) conceptCells++;
    if (role[i] !== ROLE_DESIGNED) continue;
    const dz = existing[i] - design[i];
    if (dz > 0) {
      cut += dz;
      cutCells++;
    } else if (dz < 0) {
      fill -= dz;
      fillCells++;
    }
  }
  return { cut: cut * area, fill: fill * area, cutArea: cutCells * area, fillArea: fillCells * area, conceptCells };
}
