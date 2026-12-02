// Undo, redo, snapshots and option views (M1-04).
import test from "node:test";
import assert from "node:assert/strict";
import { History } from "../../src/yard/doc/history.ts";
import { copyOptionOp, optionView } from "../../src/yard/doc/branches.ts";
import { applyOp } from "../../src/yard/doc/apply.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import { emptyDoc, type Doc } from "../../src/yard/doc/document.ts";

const id = (n: number): string => n.toString(16).padStart(32, "0");
const SQUARE = { type: "Polygon", coordinates: [[[705002, 5659022], [705012, 5659022], [705012, 5659030], [705002, 5659030], [705002, 5659022]]] };
const meta = (n: number) => ({ op_id: id(n), origin: "hand", at: "2026-12-02" });
const STAMP = id(0xa000);
const addStamp = (n: number, stampId = STAMP, option = "A") => ({
  op: "add", ...meta(n), target: "stamp", id: stampId, kind: "terrace", option, geometry_projected: SQUARE,
  values: { level_m: { v: 1000, src: "default" } },
});
const setLevel = (n: number) => ({ op: "update", ...meta(n), id: STAMP, values: { level_m: { v: 1000 + n, src: "user" } } });
const log = (): unknown[] => [addStamp(1), ...Array.from({ length: 119 }, (_, i) => setLevel(i + 2)), ];

function fold(ops: unknown[], count: number): Doc {
  let doc = emptyDoc();
  for (const op of ops.slice(0, count)) doc = applyOp(doc, op);
  return doc;
}

test("120 ops, undo 70, redo 20 equals the fold of the first 70 ops, in at most 50 applies", () => {
  const ops = log();
  let calls = 0;
  const counting = (doc: Doc, op: unknown): Doc => { calls += 1; return applyOp(doc, op); };
  const history = new History(emptyDoc(), counting);
  for (const op of ops) history.push(op);
  assert.equal(history.cursor, 120);
  history.undo(70);
  assert.equal(history.cursor, 50);
  calls = 0;
  history.redo(20);
  assert.ok(calls <= 50, `redo used ${calls} applies`);
  assert.equal(history.cursor, 70);
  assert.equal(canonicalJson(history.doc), canonicalJson(fold(ops, 70)));
  for (const k of [0, 1, 49, 50, 51, 99, 100, 119, 120]) {
    assert.equal(canonicalJson(history.docAt(k)), canonicalJson(fold(ops, k)), `docAt(${k})`);
  }
});

test("a new op after undo truncates redo", () => {
  const history = new History(emptyDoc());
  for (const op of log().slice(0, 10)) history.push(op);
  history.undo(3);
  assert.equal(history.canRedo, true);
  history.push(setLevel(500));
  assert.equal(history.canRedo, false);
  assert.equal(history.ops.length, 8);
  assert.equal(history.canUndo, true);
});

test("a refused op changes nothing", () => {
  const history = new History(emptyDoc());
  history.push(addStamp(1));
  const before = canonicalJson(history.doc);
  assert.throws(() => history.push(addStamp(2)), /already used/); // same id
  assert.equal(history.cursor, 1);
  assert.equal(canonicalJson(history.doc), before);
});

test("undo and redo clamp at the ends", () => {
  const history = new History(emptyDoc());
  assert.equal(history.canUndo, false);
  history.push(addStamp(1));
  history.undo(5);
  assert.equal(history.cursor, 0);
  history.redo(5);
  assert.equal(history.cursor, 1);
  assert.equal(history.canRedo, false);
});

test("copy A to B, then edit B: A is unchanged", () => {
  const history = new History(emptyDoc());
  history.push(addStamp(1));
  const before = canonicalJson(optionView(history.doc, "A"));
  let next = 100;
  history.push(copyOptionOp(history.doc, "A", "B", () => id(next++), meta(2)));
  const copy = optionView(history.doc, "B").stamps[0];
  assert.notEqual(copy.id, STAMP);
  history.push({ op: "update", ...meta(3), id: copy.id, values: { level_m: { v: 1234, src: "user" } } });
  assert.equal(canonicalJson(optionView(history.doc, "A")), before);
  assert.equal(optionView(history.doc, "B").stamps[0].params.level_m.value, 1234);
  assert.deepEqual(Object.keys(optionView(history.doc, "B").options), ["B"]);
});
