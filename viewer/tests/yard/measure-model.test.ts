import test from "node:test";
import assert from "node:assert/strict";
import { measure } from "../../src/yard/interact/measure.ts";
import { measureRows } from "../../src/yard/hud/measure-model.ts";
import { chipModel } from "../../src/yard/hud/chip-model.ts";
import { planeTerrain } from "./terrain.test.ts";

const prov = (basis: string) => ({ source: "HRDEM", method: `${basis} DEM`, acquired: "2026-01-01" });
const rows = (m: ReturnType<typeof measure>) => measureRows(m, prov).map(r => ({ label: r.label, ...chipModel(r.quantity) }));

test("a measured ramp reads 10.00 m, 0.00 ± 0.15, 2.00 ± 0.15, 2.00 ± 0.21 m and 20.0 ± 2.1 %", () => {
  const out = rows(measure(planeTerrain(), { x: 0, y: 0 }, { x: 0, y: 10 }, 0.15));
  assert.deepEqual(out.map(r => r.text), ["10.00 m", "0.00 ± 0.15 m", "2.00 ± 0.15 m", "2.00 ± 0.21 m", "20.0 ± 2.1 %"]);
  assert.deepEqual(out.map(r => r.badge.letter), ["D", "M", "M", "M", "M"]);
});

test("an inferred end shows its larger sigma and the inferred badge on what depends on it", () => {
  const t = planeTerrain();
  t.status[0] = 2;
  const out = rows(measure(t, { x: 0, y: 0 }, { x: 0, y: 10 }, b => (b === "inferred" ? 0.5 : 0.15)));
  assert.deepEqual(out.map(r => r.text), ["10.00 m", "0.00 ± 0.15 m", "2.00 ± 0.50 m", "2.00 ± 0.52 m", "20.0 ± 5.2 %"]);
  assert.deepEqual(out.map(r => r.badge.letter), ["D", "M", "I", "I", "I"]);
});

test("an unknown measurement is one row that says why", () => {
  const out = rows(measure(planeTerrain(), { x: 3, y: 3 }, { x: 3, y: 3 }, 0.15));
  assert.equal(out.length, 1);
  assert.equal(out[0]!.text, "Not known: The two points are the same place, so there is no slope.");
  assert.equal(out[0]!.badge.letter, "?");
});
