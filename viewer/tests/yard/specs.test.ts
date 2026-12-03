// Run with: node --test tests/yard/specs.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { specsFromDoc } from "../../src/yard/kernel/specs.ts";
import type { Doc } from "../../src/yard/doc/document.ts";

const fx = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/grading/specs_from_doc.json", import.meta.url), "utf8"));

test("specsFromDoc gives the specs of the shared fixture, stamps first, shifted by the origin", () => {
  const got = specsFromDoc(fx.doc as Doc, fx.option, fx.origin).map((s) => ({ type: "ring" in s ? "terrace" : "berm", ...s }));
  assert.deepEqual(got, fx.expected);
});

test("a terrace without stored edges is refused, not defaulted", () => {
  const doc = structuredClone(fx.doc);
  delete doc.stamps[0].params.edges;
  assert.throws(() => specsFromDoc(doc as Doc, "A", [0, 0]), /no stored edges/);
});
