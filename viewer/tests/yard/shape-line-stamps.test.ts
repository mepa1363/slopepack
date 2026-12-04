// Run with: node --test tests/yard/shape-line-stamps.test.ts
// The op each line tool builds: geometry and parameters, no three.js.
import test from "node:test";
import assert from "node:assert/strict";
import { applyOp } from "../../src/yard/doc/apply.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { bermOp, pathOp, stepsOp, type Pt } from "../../src/yard/interact/shape.ts";
import { specsFromDoc } from "../../src/yard/kernel/specs.ts";

const meta = { at: "2026-12-04", opId: "b".repeat(32), option: "A" };
const id = "a".repeat(32);
const line: Pt[] = [[705000, 5659000], [705012, 5659000], [705012, 5659006]];

const pathValues = { width_m: 1, regrade: false, touched: { width: false, regrade: false } };
const bermValues = { height_m: 0.5, width_m: 2, touched: { height: false, width: false } };
const stepValues = { width_m: 1, touched: { width: false } };

test("pathOp is one add of a path along the drawn line, defaults labelled default", () => {
  const op = pathOp(line, pathValues, id, meta) as any;
  assert.deepEqual(op, {
    op: "add", op_id: meta.opId, origin: "hand", at: meta.at, target: "stamp", id, kind: "path", option: "A",
    note: "drawn path",
    geometry_projected: { type: "LineString", coordinates: line },
    values: {
      width_m: { v: 1, src: "default" },
      max_cross_slope_pct: { v: 2, src: "default" },
      regrade: { v: false, src: "default" },
    },
  });
});

test("pathOp labels a chosen width and regrade as user, and shortens a long stroke to its ends", () => {
  const chosen = pathOp(line, { width_m: 1.5, regrade: true, touched: { width: true, regrade: true } }, id, meta) as any;
  assert.deepEqual(chosen.values, {
    width_m: { v: 1.5, src: "user" },
    max_cross_slope_pct: { v: 2, src: "default" },
    regrade: { v: true, src: "user" },
  });
  const many: Pt[] = Array.from({ length: 1000 }, (_, i) => [705000 + i * 0.01, 5659000]);
  const op = pathOp(many, pathValues, id, meta) as any;
  assert.deepEqual(op.geometry_projected.coordinates, [many[0], many[999]]);
  assert.throws(() => pathOp([line[0]!], pathValues, id, meta), /at least two points/);
});

test("bermOp is a berm stamp; a negative height is the same kind, a swale", () => {
  const mound = bermOp(line, bermValues, id, meta) as any;
  assert.equal(mound.kind, "berm");
  assert.equal(mound.target, "stamp");
  assert.deepEqual(mound.geometry_projected, { type: "LineString", coordinates: line });
  assert.deepEqual(mound.values, {
    height_m: { v: 0.5, src: "default" },
    width_m: { v: 2, src: "default" },
  });
  const swale = bermOp(line, { height_m: -0.5, width_m: 2, touched: { height: true, width: false } }, id, meta) as any;
  assert.equal(swale.kind, "berm");
  assert.deepEqual(swale.values, {
    height_m: { v: -0.5, src: "user" },
    width_m: { v: 2, src: "default" },
  });
});

test("stepsOp stores the engine's step parameters on the drawn line", () => {
  const op = stepsOp(line, stepValues, id, meta) as any;
  assert.deepEqual(op, {
    op: "add", op_id: meta.opId, origin: "hand", at: meta.at, target: "stamp", id, kind: "steps", option: "A",
    note: "drawn steps",
    geometry_projected: { type: "LineString", coordinates: line },
    values: {
      max_riser_m: { v: 0.17, src: "default" },
      tread_m: { v: 0.3, src: "default" },
      width_m: { v: 1, src: "default" },
      landing_every_n: { v: 0, src: "default" },
    },
  });
  const wide = stepsOp(line, { width_m: 1.2, touched: { width: true } }, id, meta) as any;
  assert.equal(wide.values.width_m.v, 1.2);
  assert.equal(wide.values.width_m.src, "user");
  assert.equal(wide.values.max_riser_m.src, "default");
  assert.equal(wide.values.tread_m.v, 0.3);
  assert.equal(wide.values.landing_every_n.v, 0);
});

test("applying the ops stores those params, and the grade specs are the path and the berm", () => {
  let doc = emptyDoc();
  doc = applyOp(doc, pathOp(line, pathValues, id, meta));
  doc = applyOp(doc, bermOp(line, bermValues, "c".repeat(32), meta));
  doc = applyOp(doc, stepsOp(line, stepValues, "d".repeat(32), meta));
  assert.deepEqual(doc.stamps.map((s) => s.kind), ["path", "berm", "steps"]);
  assert.deepEqual(doc.stamps[0]!.params, {
    width_m: { value: 1, source: "default" },
    max_cross_slope_pct: { value: 2, source: "default" },
    regrade: { value: false, source: "default" },
  });
  assert.deepEqual(doc.stamps[1]!.params, {
    height_m: { value: 0.5, source: "default" },
    width_m: { value: 2, source: "default" },
  });
  assert.deepEqual(doc.stamps[2]!.params, {
    max_riser_m: { value: 0.17, source: "default" },
    tread_m: { value: 0.3, source: "default" },
    width_m: { value: 1, source: "default" },
    landing_every_n: { value: 0, source: "default" },
  });
  const specs = specsFromDoc(doc, "A", [705000, 5659000]);
  assert.deepEqual(specs, [
    {
      id, line: [[0, 0], [12, 0], [12, 6]], width_m: 1, max_cross_slope_pct: 2,
      max_long_slope_pct: null, regrade: false, role: "designed",
    },
    { id: "c".repeat(32), line: [[0, 0], [12, 0], [12, 6]], height_m: 0.5, width_m: 2, role: "designed" },
  ]);
});
