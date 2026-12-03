// M6-01: duplicate A -> B, delete B, undo -> B is back with the same ids (UI guide §5.2).
import test from "node:test";
import assert from "node:assert/strict";
import { History } from "../../src/yard/doc/history.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import { activeAfter, createOptionOp, deleteOptionOp, duplicateOptionOp, renameOptionOp, ribbonTabs } from "../../src/yard/hud/options-model.ts";

const id = (n: number): string => n.toString(16).padStart(32, "0");
const meta = (n: number) => ({ op_id: id(n), origin: "hand", at: "2026-12-02" });
const SQUARE = { type: "Polygon", coordinates: [[[705002, 5659022], [705012, 5659022], [705012, 5659030], [705002, 5659030], [705002, 5659022]]] };
const stamp = { op: "add", ...meta(1), target: "stamp", id: id(0xa1), kind: "terrace", option: "A", geometry_projected: SQUARE, values: { level_m: { v: 1000, src: "user" } } };
const bed = { op: "add", ...meta(2), target: "object", id: id(0xa2), kind: "fire_pit", option: "A", geometry_projected: { type: "Polygon", coordinates: [[[705020, 5659022], [705021, 5659022], [705021, 5659023], [705020, 5659023], [705020, 5659022]]] }, values: { diameter_m: { v: 1, src: "default" } } };

function setup(): History {
  const h = new History(emptyDoc({ A: "Patio" }));
  h.push(stamp);
  h.push(bed);
  return h;
}

test("duplicate A to B, delete B, undo: B is restored with the same ids", () => {
  const h = setup();
  let next = 100;
  const { slot, op } = duplicateOptionOp(h.doc, "A", () => id(next++), meta(10));
  assert.equal(slot, "B");
  h.push(op);
  const copied = [...h.doc.stamps, ...h.doc.objects].filter((i) => i.option === "B");
  assert.equal(copied.length, 2);
  assert.deepEqual(copied.map((i) => i.id).sort(), [id(100), id(101)]);
  assert.ok(copied.every((i) => i.id !== id(0xa1) && i.id !== id(0xa2)));
  const before = canonicalJson(h.doc);
  h.push(deleteOptionOp("B", meta(11)));
  assert.equal(h.doc.options.B, undefined);
  assert.equal([...h.doc.stamps, ...h.doc.objects].filter((i) => i.option === "B").length, 0);
  h.undo();
  assert.equal(canonicalJson(h.doc), before);
  assert.deepEqual([...h.doc.stamps, ...h.doc.objects].filter((i) => i.option === "B").map((i) => i.id).sort(), [id(100), id(101)]);
});

test("the ribbon lists A, B, C that exist, marks the active one, and names a copy", () => {
  const h = setup();
  h.push(duplicateOptionOp(h.doc, "A", (() => { let n = 100; return () => id(n++); })(), meta(10)).op);
  assert.deepEqual(ribbonTabs(h.doc, "B"), [
    { letter: "A", name: "Patio", active: false },
    { letter: "B", name: "Patio copy", active: true },
  ]);
});

test("rename changes the name only; an empty name is refused", () => {
  const h = setup();
  h.push(renameOptionOp("A", "  Terraces ", meta(10)));
  assert.equal(h.doc.options.A, "Terraces");
  assert.throws(() => renameOptionOp("A", "  ", meta(11)));
});

test("a fourth option is refused with the plain sentence; create fills the first free slot", () => {
  const h = setup();
  const b = createOptionOp(h.doc, meta(10));
  assert.equal(b.slot, "B");
  h.push(b.op);
  h.push(createOptionOp(h.doc, meta(11)).op);
  assert.deepEqual(Object.keys(h.doc.options), ["A", "B", "C"]);
  assert.throws(() => createOptionOp(h.doc, meta(12)), /three options/);
  assert.throws(() => duplicateOptionOp(h.doc, "A", () => id(900), meta(13)), /three options/);
});

test("after deleting the active option the first remaining one is active", () => {
  const h = setup();
  h.push(createOptionOp(h.doc, meta(10)).op);
  h.push(deleteOptionOp("B", meta(11)));
  assert.equal(activeAfter(h.doc, "B"), "A");
  assert.equal(activeAfter(h.doc, "A"), "A");
});

test("a long name is cut to 256 code points; deleting the last option leaves none active", () => {
  const h = setup();
  h.push(renameOptionOp("A", "😀".repeat(300), meta(10)));
  assert.equal(Array.from(h.doc.options.A!).length, 256);
  h.push(deleteOptionOp("A", meta(11)));
  assert.equal(activeAfter(h.doc, "A"), null);
});
