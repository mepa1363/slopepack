// Which source cells the GPU terrain grid samples when the lot has more cells than the tier allows
// (spec §8.2: a tier cap on vertices per side). Pure, so node tests it.

export interface GridPlan {
  nx: number;
  ny: number;
  /** Source column of each grid column; strictly increasing, first 0, last width - 1. */
  cols: Int32Array;
  rows: Int32Array;
}

function pick(count: number, cap: number): Int32Array {
  const n = Math.min(count, Math.max(2, cap));
  const out = new Int32Array(n);
  for (let i = 0; i < n; i++) out[i] = n === count ? i : Math.round((i * (count - 1)) / (n - 1));
  return out;
}

export function planTerrainGrid(width: number, height: number, capPerSide: number): GridPlan {
  const cols = pick(width, capPerSide), rows = pick(height, capPerSide);
  return { nx: cols.length, ny: rows.length, cols, rows };
}
