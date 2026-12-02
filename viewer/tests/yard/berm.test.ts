// Run with: node --test tests/yard/berm.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { rasterizeStamps, type BermSpec } from "../../src/yard/kernel/stamps.ts";
import { type Grid } from "../../src/yard/kernel/raster.ts";

const fx = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/grading/berm_flat.json", import.meta.url), "utf8"));
const g: Grid = fx.grid;
const flat = new Float64Array(g.nx * g.ny);
const specs = (height?: number): BermSpec[] =>
  fx.stamps.map((s: any) => ({ id: s.id, line: s.line, height_m: height ?? s.height_m, width_m: s.width_m, role: s.role }));
const probe = (z: ArrayLike<number>, x: number, y: number) =>
  z[Math.round((g.yTop - y) / g.cell - 0.5) * g.nx + Math.round((x - g.x0) / g.cell - 0.5)];

test("berm: centreline 0.500, edge 0.000, cosine in between, unchanged beyond (shared fixture)", () => {
  const out = rasterizeStamps(flat, g, specs());
  const e = fx.expected;
  assert.ok(Math.abs(probe(out.design, e.centre.x, e.centre.y) - 0.5) < 1e-9);
  for (const p of e.probes) assert.ok(Math.abs(probe(out.design, p.x, p.y) - p.design) < 1e-9, JSON.stringify(p));
  assert.ok(Math.abs(probe(out.design, e.ends_open.x, e.ends_open.y) - e.ends_open.design) < 1e-9);
  let sum = 0;
  let changed = 0;
  for (const v of out.design) { sum += v; if (Math.abs(v) > 1e-9) changed++; }
  assert.ok(Math.abs(sum - e.design_sum) < 1e-9);
  assert.equal(changed, e.changed_cells);
});

test("swale digs the same profile", () => {
  const out = rasterizeStamps(flat, g, specs(-0.5));
  assert.ok(Math.abs(probe(out.design, 0.1, 5.1) - fx.expected.swale_centre) < 1e-9);
});

test("bad berms are refused", () => {
  assert.throws(() => rasterizeStamps(flat, g, [{ ...specs()[0], width_m: 0 }]));
  assert.throws(() => rasterizeStamps(flat, g, [{ ...specs()[0], height_m: NaN }]));
});

test("a berm listed before a pad still adds on top of it", () => {
  const oc = fx.expected.order_case;
  const out = rasterizeStamps(flat, g, [...specs(), { id: oc.pad.id, ring: oc.pad.ring, level_m: oc.pad.level_m, role: "designed" }]);
  assert.ok(Math.abs(probe(out.design, oc.probe.x, oc.probe.y) - oc.probe.design) < 1e-9);
});
