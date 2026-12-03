// M5-02: a drawn shape becomes design ops. A patio is one batch (terrace stamp + pavers paint).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { drawnShapeOp, meanGround } from "../../src/yard/interact/drawn-ops.ts";
import { History } from "../../src/yard/doc/history.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import { decode } from "../../src/yard/doc/paint.ts";
import type { DrawPreview } from "../../src/yard/interact/freehand.ts";

const base = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/ops/paint.json", import.meta.url), "utf8")).base;
// A 4 m x 6 m rectangle on the plane z = 0.2 * (y - 5659000): y runs 8..14, so the mean ground is 2.2 m.
const ring: [number, number][] = [[705002, 5659008], [705006, 5659008], [705006, 5659014], [705002, 5659014]];
const preview = {
  geometry: { type: "Polygon", coordinates: [[...ring, ring[0]]] },
  closed: true,
  allowed_kinds: [],
  report: { headline: "", closed: true, gap_m: 0, kept_raw: false, total_change_m: 0, corrections: [], flags: [] },
} as unknown as DrawPreview;
const plane = (_x: number, y: number) => 0.2 * (y - 5659000);
let n = 0;
const ctx = { option: "A", at: "2026-12-02", mintId: () => (++n).toString(16).padStart(32, "0"), heightAt: plane };

test("the mean ground under a 4 x 6 ring on z = 0.2 y is 2.20 m", () => {
  assert.equal(meanGround(ring, plane), 2.2);
});

test("a ring with no ground under it has no mean, and the shape is refused", () => {
  assert.equal(meanGround(ring, () => null), null);
  assert.throws(() => drawnShapeOp(preview, "patio", { ...ctx, heightAt: () => null }), /ground/);
});

test("a closed stroke chosen as patio is one batch: a terrace stamp at the mean ground plus pavers", () => {
  const op = drawnShapeOp(preview, "patio", ctx) as { op: string; ops: any[]; origin: string };
  assert.equal(op.op, "batch");
  assert.equal(op.ops.length, 2);
  assert.equal(op.ops[0].target, "stamp");
  assert.equal(op.ops[0].kind, "terrace");
  assert.deepEqual(op.ops[0].values.level_m, { v: 2.2, src: "default" });
  assert.equal(op.ops[1].op, "paint");
  assert.equal(op.ops[1].stroke.paint_class, "pavers");
  assert.equal(op.ops[1].stroke.mode, "fill");
});

test("one undo removes both the stamp and the paint, byte for byte", () => {
  const history = new History(base);
  const before = canonicalJson(history.doc);
  history.push(drawnShapeOp(preview, "patio", ctx));
  assert.equal(history.doc.stamps.length, 1);
  const paint = history.doc.paint as unknown as { classes: string[]; runs: [number, number, number, number][] };
  assert.deepEqual(paint.classes, ["pavers"]);
  assert.equal(decode(paint.runs).size, 2400); // 40 x 60 cells
  history.undo();
  assert.equal(canonicalJson(history.doc), before);
  history.redo();
  assert.equal(history.doc.stamps.length, 1);
});

test("a lawn is a lawn fill and nothing else; path, bed and fence are not built here yet", () => {
  const op = drawnShapeOp(preview, "lawn", ctx) as { op: string; stroke: { paint_class: string; mode: string } };
  assert.equal(op.op, "paint");
  assert.equal(op.stroke.paint_class, "lawn");
  assert.throws(() => drawnShapeOp(preview, "path", ctx), /not built/);
});

test("a patio level is a whole centimetre without float noise, and an outline of 82 or more points is refused", () => {
  const level = (z: number) => meanGround(ring, () => z);
  assert.equal(level(1000.04), 1000.04);
  assert.equal(String(level(1000.04)), "1000.04");
  const many = Array.from({ length: 82 }, (_, k) => [705002 + (k % 2), 5659008 + k * 0.01]);
  const big = { ...preview, geometry: { type: "Polygon", coordinates: [[...many, many[0]]] } } as unknown as DrawPreview;
  assert.throws(() => drawnShapeOp(big, "patio", ctx), /too many corners/);
  assert.equal((drawnShapeOp(big, "lawn", ctx) as { op: string }).op, "paint"); // a lawn keeps its own limit
});
