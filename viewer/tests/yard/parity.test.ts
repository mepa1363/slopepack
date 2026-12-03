// Design-op apply parity, TypeScript side (M1-03). The same fixtures run in tests/yard/test_parity.py.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { applyOp, OBJECT_PARAMS } from "../../src/yard/doc/apply.ts";
import { OpRefused } from "../../src/yard/doc/document.ts";
import { STAMP_PARAMS } from "../../src/yard/doc/stamps.ts";
import { canonicalJson, CanonicalError } from "../../src/yard/doc/canonical.ts";

const dir = new URL("../../../tests/fixtures/yard/ops/", import.meta.url);
const load = (name: string) => JSON.parse(readFileSync(new URL(`${name}.json`, dir), "utf8"));
const basic = load("basic");
const refusals = load("refusals");
const stampSteps = load("stamps");

test("basic ops give the expected document after each step", () => {
  let doc = basic.base;
  basic.steps.forEach((step: { op: unknown; expected: unknown }, i: number) => {
    doc = applyOp(doc, step.op as never);
    assert.equal(canonicalJson(doc), canonicalJson(step.expected), `step ${i + 1}`);
    assert.equal(canonicalJson(doc), (step as unknown as { canonical: string }).canonical, `step ${i + 1} bytes`);
  });
});

test("stamp and brush ops give the expected document after each step", () => {
  let doc = stampSteps.base;
  stampSteps.steps.forEach((step: { op: unknown; expected: unknown; canonical: string }, i: number) => {
    doc = applyOp(doc, step.op as never);
    assert.equal(canonicalJson(doc), canonicalJson(step.expected), `step ${i + 1}`);
    assert.equal(canonicalJson(doc), step.canonical, `step ${i + 1} bytes`);
  });
});

test("stamp params match the table the Python side keeps", () => {
  assert.deepEqual(STAMP_PARAMS, load("stamp_params"));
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

test("object params match the table the Python side keeps", () => {
  assert.deepEqual(OBJECT_PARAMS, load("object_params"));
});

test("a plant stored without a bed_id key does not break removing an object", () => {
  const doc = structuredClone(refusals.docs.with_bed);
  delete doc.plants[0].bed_id;
  const after = applyOp(doc, { ...basic.steps[2].op, id: doc.objects[0].id });
  assert.deepEqual(after.objects, []);
  assert.ok(after.tombstones.includes(doc.objects[0].id));
});

test("moving an item clears its ground sigma", () => {
  const last = basic.steps[basic.steps.length - 1].expected;
  const stamp = last.stamps[0];
  const doc = { ...last, stamps: [{ ...stamp, provenance: { ...stamp.provenance, sigma_v_m: 0.2 } }] };
  const op = { op: "update", op_id: "00000000000000000000000000000072", origin: "hand", at: "2026-12-03", id: stamp.id, geometry_projected: stamp.geometry_projected };
  assert.equal(applyOp(doc, op).stamps[0].provenance.sigma_v_m, null);
});
