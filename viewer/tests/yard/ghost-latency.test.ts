// M3-11 latency: the ghost is one stamp rasterisation plus the prism cut/fill sum, on a worker thread in the
// page. This measures that CPU work in node on this machine. It is NOT the spec's p95 <= 100 ms (ghost) or
// <= 150 ms (phone stamp-to-chip) result: those need frames on real hardware, and a CI or laptop number never
// gives a pass for a phone. The test only fails if the work is absurdly slow (> 1 s).
import test from "node:test";
import assert from "node:assert/strict";
import { prismCutFill } from "../../src/yard/kernel/cutfill.ts";
import { rasterizeStamps, type TerraceSpec } from "../../src/yard/kernel/stamps.ts";
import type { Grid } from "../../src/yard/kernel/raster.ts";

test("ghost work for one pad with batter on a 512 x 512 grid: p95 over 60 runs is recorded", () => {
  const g: Grid = { x0: 0, yTop: 256, cell: 0.5, nx: 512, ny: 512 };
  const existing = new Float32Array(g.nx * g.ny);
  for (let r = 0; r < g.ny; r++) for (let c = 0; c < g.nx; c++) existing[r * g.nx + c] = 0.2 * (g.yTop - (r + 0.5) * g.cell);
  const times: number[] = [];
  for (let i = 0; i < 60; i++) {
    const spec: TerraceSpec = { id: "t", ring: [[100, 100], [112 + i * 0.01, 100], [112, 108], [100, 108]], level_m: 21 + i * 0.05, role: "designed", edges: "wbwb" };
    const t0 = performance.now();
    const r = rasterizeStamps(existing, g, [spec]);
    prismCutFill(existing, r.design, r.role, g, r.daylit);
    times.push(performance.now() - t0);
  }
  times.sort((a, b) => a - b);
  const p95 = times[Math.floor(times.length * 0.95)]!;
  console.log(`ghost-latency node p95 = ${p95.toFixed(1)} ms, median = ${times[30]!.toFixed(1)} ms (512 x 512, this machine, not a phone)`);
  assert.ok(p95 < 1000);
});
