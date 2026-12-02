// Design-op apply parity, TypeScript side (M1-03). The same fixtures run in tests/yard/test_parity.py.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { applyOp } from "../../src/yard/doc/apply.ts";
import { OpRefused } from "../../src/yard/doc/document.ts";
import { canonicalJson, CanonicalError } from "../../src/yard/doc/canonical.ts";

const dir = new URL("../../../tests/fixtures/yard/ops/", import.meta.url);
const load = (name: string) => JSON.parse(readFileSync(new URL(`${name}.json`, dir), "utf8"));
const basic = load("basic");
const refusals = load("refusals");

test("basic ops give the expected document after each step", () => {
  let doc = basic.base;
  basic.steps.forEach((step: { op: unknown; expected: unknown }, i: number) => {
    doc = applyOp(doc, step.op as never);
    assert.equal(canonicalJson(doc), canonicalJson(step.expected), `step ${i + 1}`);
  });
});

test("apply does not change its input", () => {
  const before = canonicalJson(basic.base);
  applyOp(basic.base, basic.steps[0].op);
  assert.equal(canonicalJson(basic.base), before);
});

for (const c of refusals.cases) {
  test(`refusal ${c.name} is ${c.code}`, () => {
    const doc = refusals.docs[c.doc];
    const before = canonicalJson(doc);
    let code = "";
    try {
      applyOp(doc, c.op);
    } catch (err) {
      if (!(err instanceof OpRefused)) throw err;
      code = err.code;
    }
    assert.equal(code, c.code);
    assert.equal(canonicalJson(doc), before);
  });
}

test("canonical json rules", () => {
  assert.equal(canonicalJson({ b: 1.0, a: [1.5, true, null, "é"] }), '{"a":[1.5,true,null,"é"],"b":1}');
  for (const bad of [NaN, Infinity, 1e-5, 1e15]) {
    assert.throws(() => canonicalJson({ x: bad }));
  }
  assert.equal(canonicalJson(-0), "0");
  assert.ok(CanonicalError);
});
