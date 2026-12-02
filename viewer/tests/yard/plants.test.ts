// Run with: node --test tests/yard/plants.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { applyOp } from "../../src/yard/doc/apply.ts";
import { hedgeOp, massOp, bedMassOp, singlePlantOp, MAX_PLANTS_PER_ACTION } from "../../src/yard/doc/plants.ts";

const refusals = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/ops/refusals.json", import.meta.url), "utf8"));
const bedDoc = () => structuredClone(refusals.docs.with_bed);
let n = 0x1000;
const mint = () => (n++).toString(16).padStart(32, "0");
const meta = { origin: "hand", at: "2026-12-02" } as const;
const leaves = (op: { op: string; ops?: unknown[] }) => (op.op === "batch" ? (op.ops as Record<string, any>[]) : [op as Record<string, any>]);

test("a 10.0 m hedge at 0.75 m spacing is 14 plants, the first at 0 and the last at 9.75", () => {
  const line: [number, number][] = [[700000, 5660000], [700000, 5660010]];
  const op = hedgeOp({ species: "brandon_cedar", option: "A", line, spacing_m: 0.75 }, mint, meta);
  const adds = leaves(op);
  assert.equal(adds.length, 14);
  assert.ok(Math.abs(adds[0].geometry_projected.coordinates[1] - 5660000) < 1e-9);
  assert.ok(Math.abs(adds[13].geometry_projected.coordinates[1] - 5660009.75) < 1e-9);
  assert.ok(adds.every((a) => a.op === "add" && a.target === "plant" && a.kind === "brandon_cedar" && a.note));
  assert.match(String(adds[0].note), /hedge, 0\.75 m spacing/);
});

test("a hedge on a bent line is spaced by arc length", () => {
  const line: [number, number][] = [[0, 0], [0, 3], [3, 3]]; // 6 m
  const adds = leaves(hedgeOp({ species: "saskatoon", option: "A", line, spacing_m: 1.5 }, mint, meta));
  assert.equal(adds.length, 5);
  assert.deepEqual(adds[2].geometry_projected.coordinates, [0, 3]);
  assert.deepEqual(adds[4].geometry_projected.coordinates, [3, 3]);
});

test("mass planting a 4 x 3 m polygon at 1 per m2 is 12 plants on a 1 m grid, all inside", () => {
  const ring: [number, number][] = [[0, 0], [4, 0], [4, 3], [0, 3], [0, 0]];
  const adds = leaves(massOp({ species: "hosta", option: "A", ring, density_per_m2: 1 }, mint, meta));
  assert.equal(adds.length, 12);
  assert.deepEqual(adds[0].geometry_projected.coordinates, [0.5, 0.5]);
  for (const a of adds) {
    const [x, y] = a.geometry_projected.coordinates;
    assert.ok(x > 0 && x < 4 && y > 0 && y < 3);
    assert.equal(a.bed_id, undefined);
  }
});

test("mass planting into a bed sets bed_id and the bed's option, and apply accepts the batch", () => {
  const doc = bedDoc();
  const bed = doc.objects[0];
  const op = bedMassOp(doc, { bed_id: bed.id, species: "daylily", density_per_m2: 2 }, mint, meta);
  const adds = leaves(op);
  assert.ok(adds.length > 1 && adds.every((a) => a.bed_id === bed.id && a.option === bed.option));
  const after = applyOp(doc, op);
  assert.equal(after.plants.length, doc.plants.length + adds.length);
});

test("one action refuses more than the batch limit, and refuses a bad spacing or density", () => {
  const line: [number, number][] = [[0, 0], [0, 100]];
  assert.equal(MAX_PLANTS_PER_ACTION, 200);
  assert.throws(() => hedgeOp({ species: "hosta", option: "A", line, spacing_m: 0.4 }, mint, meta), /At most 200/);
  assert.throws(() => hedgeOp({ species: "hosta", option: "A", line, spacing_m: 0 }, mint, meta), /spacing/);
  const ring: [number, number][] = [[0, 0], [4, 0], [4, 3], [0, 3], [0, 0]];
  assert.throws(() => massOp({ species: "hosta", option: "A", ring, density_per_m2: -1 }, mint, meta), /density/);
});

test("a single plant is one add op with a point geometry", () => {
  const op = singlePlantOp({ species: "peony", option: "A", at: [5, 6] }, mint, meta) as Record<string, any>;
  assert.equal(op.op, "add");
  assert.deepEqual(op.geometry_projected, { type: "Point", coordinates: [5, 6] });
  assert.deepEqual(op.values, {});
});

test("a species that is not in the catalogue is refused before any op is made", () => {
  assert.throws(() => singlePlantOp({ species: "oak_typo", option: "A", at: [0, 0] }, mint, meta), /not in the species catalogue/);
});
