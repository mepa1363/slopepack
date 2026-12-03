// Run with: node --test tests/yard/shape-chips.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { chipModel } from "../../src/yard/hud/chip-model.ts";
import { shapeNumbers } from "../../src/yard/hud/shape-chips.ts";
import type { GradePreview } from "../../src/yard/kernel/preview.ts";
import type { OptionCheck, Quantity } from "../../src/pack.ts";

const q = (value: number | null, extra: Partial<Quantity> = {}): Quantity => ({
  value, low: value === null ? null : value - 0.4, high: value === null ? null : value + 0.4, sigma: null, unit: "m3", status: "designed",
  prov: ["options"], method: "prism sum", reason: null, ...extra,
});
const wall = (id: string, h: number | null, permit: boolean | null, reason: string | null = null) =>
  ({ id, type: "block", length_m: q(4), max_height_m: q(h, { unit: "m", low: null, high: null }), combined_height_m: q(h), combined_with: [], permit, reason });
const engine = (walls: any[], cut = q(10), fill = q(10)): OptionCheck =>
  ({ option: "A", cut_m3: cut, fill_m3: fill, walls, concept_area_m2: q(3.2, { unit: "m2" }) }) as unknown as OptionCheck;
const preview = (cut: number | null, reason: string | null = null, conceptCells = 0): GradePreview =>
  ({ design: new Float64Array(), role: new Uint8Array(), cut, fill: cut, reason, conceptCells, conceptAreaM2: 0, walls: new Map([["s:e0", { samples: [], length: 4, maxHeight: 0.5, unknown: 0 }]]) });

test("a current engine value shows with its range and badge D", () => {
  const n = shapeNumbers(preview(9), engine([]), "s");
  const m = chipModel(n.cut.q, { preview: n.cut.preview });
  assert.equal(m.badge.letter, "D");
  assert.match(m.text, /^10\.0 m³ \(9\.6.10\.4\)$/);
});

test("a preview shows with ~ and no range", () => {
  const n = shapeNumbers(preview(10), null, "s");
  const m = chipModel(n.cut.q, { preview: n.cut.preview });
  assert.equal(m.badge.letter, "~");
  assert.equal(m.text, "~10.0 m³");
});

test("an engine unknown is never replaced by a preview number", () => {
  const n = shapeNumbers(preview(10), engine([], q(null, { status: "unknown", reason: "a stamp reaches past the DEM, so its volume is not known" })), "s");
  assert.equal(n.cut.q.v, null);
  assert.equal(n.cut.q.reason, "a stamp reaches past the DEM, so its volume is not known");
  assert.equal(chipModel(n.cut.q, { preview: false }).badge.letter, "?");
});

test("walls match on the pad's id with the edge colon, so s2 never matches s", () => {
  const n = shapeNumbers(null, engine([wall("s:e0", 0.5, false), wall("s2:e1", 1.5, true), wall("s:e2", 1.8, true)]), "s");
  assert.deepEqual(n.walls.map((w) => [w.id, w.edge, w.permit]), [["s:e0", 0, null], ["s:e2", 2, "needs a permit / professional review"]]);
});

test("an unknown permit says so with the engine's reason; a preview wall never states a permit", () => {
  const e = shapeNumbers(null, engine([wall("s:e0", 1.0, null, "no rule for this height")]), "s");
  assert.equal(e.walls[0]!.permit, "permit rule not known: no rule for this height");
  const p = shapeNumbers(preview(1), null, "s");
  assert.deepEqual(p.walls.map((w) => [w.id, w.preview, w.permit, w.q.v]), [["s:e0", true, null, 0.5]]);
});

test("concept ground is named as excluded", () => {
  assert.equal(shapeNumbers(preview(1, "x", 5), null, null).concept, "concept: excluded from checks");
  assert.equal(shapeNumbers(preview(1), null, null).concept, null);
  assert.equal(shapeNumbers(null, engine([]), null).concept, "concept: excluded from checks");
});
