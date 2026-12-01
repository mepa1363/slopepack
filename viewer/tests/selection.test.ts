// Run with: node --test tests/selection.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { deleteTarget, placeToolState } from "../src/studio/selection.ts";

test("Delete acts on the most recent selection, object or feature", () => {
  assert.deepEqual(deleteTarget("object", "o1", "f1"), { kind: "object", id: "o1" });
  assert.deepEqual(deleteTarget("feature", "o1", "f1"), { kind: "feature", id: "f1" });
});

test("a selection restored from storage, with no choice made this time, deletes nothing", () => {
  assert.equal(deleteTarget(null, "o1", "f1"), null);
  assert.equal(deleteTarget(null, "o1", null), null);
  assert.equal(deleteTarget(null, null, "f1"), null);
});

test("Delete never reaches for the other selection when the latest kind has none", () => {
  assert.equal(deleteTarget("object", null, "f1"), null);
  assert.equal(deleteTarget("feature", "o1", null), null);
  assert.equal(deleteTarget(null, null, null), null);
});

test("a stored place tool is armed only when an option is chosen; otherwise it is dropped with a hint", () => {
  assert.deepEqual(placeToolState("fence", "A"), { tool: "fence", clear: false, hint: null });
  const none = placeToolState("fence", null);
  assert.equal(none.tool, null);
  assert.equal(none.clear, true);
  assert.match(none.hint!, /Choose or add an option/);
  assert.deepEqual(placeToolState(null, "A"), { tool: null, clear: false, hint: null });
  assert.deepEqual(placeToolState(null, null), { tool: null, clear: false, hint: null });
});
