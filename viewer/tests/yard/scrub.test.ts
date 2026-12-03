// M6-05: scrubbing to index k shows the document equal to fold(ops[0..k]).
import test from "node:test";
import assert from "node:assert/strict";
import { History } from "../../src/yard/doc/history.ts";
import { applyOp } from "../../src/yard/doc/apply.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import { emptyDoc, type Doc } from "../../src/yard/doc/document.ts";
import { commitScrub, originIcon, scrubDoc, timeline } from "../../src/yard/hud/history-model.ts";

const id = (n: number): string => n.toString(16).padStart(32, "0");
const SQUARE = { type: "Polygon", coordinates: [[[705002, 5659022], [705012, 5659022], [705012, 5659030], [705002, 5659030], [705002, 5659022]]] };
const stamp = (n: number, origin: string) => ({
  op: "add", op_id: id(n), origin, at: "2026-12-02", target: "stamp", id: id(0x100 + n), kind: "terrace", option: "A",
  geometry_projected: SQUARE, values: { level_m: { v: 1000 + n, src: "user" } },
});
const level = (n: number, target: number, origin = "hand") => ({
  op: "update", op_id: id(n), origin, at: "2026-12-02", id: id(0x100 + target), values: { level_m: origin === "chat" ? { v: 2000 + n, src: "text", text: "level it to 2000" } : { v: 2000 + n, src: "user" } },
});
const OPS = [
  stamp(1, "hand"), stamp(2, "template"),
  { op: "batch", op_id: id(3), origin: "chat", at: "2026-12-02", ops: [level(4, 1, "chat"), level(5, 2, "chat")] },
  level(6, 1),
];

function build(count = OPS.length): History {
  const h = new History(emptyDoc());
  for (const op of OPS.slice(0, count)) h.push(op);
  return h;
}
const fold = (k: number): Doc => OPS.slice(0, k).reduce<Doc>((d, op) => applyOp(d, op), emptyDoc());

test("scrubbing to every index k shows fold(ops[0..k]), and does not move the cursor", () => {
  const h = build();
  for (let k = 0; k <= OPS.length; k += 1) {
    assert.equal(canonicalJson(scrubDoc(h, k)), canonicalJson(fold(k)), `k=${k}`);
  }
  assert.equal(h.cursor, OPS.length);
});

test("the redo tail can be scrubbed too", () => {
  const h = build();
  h.undo(3);
  assert.equal(h.cursor, 1);
  assert.equal(canonicalJson(scrubDoc(h, 4)), canonicalJson(fold(4)));
});

test("the timeline has one dot per top-level op with its origin icon, and marks the cursor", () => {
  const h = build();
  h.undo(1);
  const t = timeline(h);
  assert.deepEqual(t.map((d) => [d.index, d.origin, d.icon, d.applied]), [
    [1, "hand", "hand", true], [2, "template", "sparkle", true], [3, "chat", "bubble", true], [4, "hand", "hand", false],
  ]);
});

test("every origin has an icon and an unknown origin is an error, not a default", () => {
  assert.deepEqual(["hand", "chat", "template", "migration"].map(originIcon), ["hand", "bubble", "sparkle", "gear"]);
  assert.throws(() => originIcon("robot"));
});

test("committing a scrub moves the cursor with undo or redo, never rewriting the log", () => {
  const h = build();
  const calls: string[] = [];
  const sync = { undo: (n: number) => { calls.push(`undo ${n}`); h.undo(n); }, redo: (n: number) => { calls.push(`redo ${n}`); h.redo(n); } };
  commitScrub(h, sync, 1);
  assert.equal(h.cursor, 1);
  commitScrub(h, sync, 3);
  assert.equal(h.cursor, 3);
  commitScrub(h, sync, 3);
  assert.deepEqual(calls, ["undo 3", "redo 2"]);
  assert.equal(h.ops.length, OPS.length);
  assert.throws(() => commitScrub(h, sync, 9));
});
