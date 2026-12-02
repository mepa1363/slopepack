// The design-op schema: the same fixtures are accepted or rejected here and by pydantic.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { designOpsSchema } from "../../src/yard/doc/schema.ts";
import { unsupportedKeywords, validateOp } from "../../src/yard/doc/validate.ts";

const dir = new URL("../../../tests/fixtures/yard/schema/", import.meta.url);
const load = (name: string): unknown => JSON.parse(readFileSync(new URL(`${name}.json`, dir), "utf8"));

test("valid_add is accepted", () => {
  assert.deepEqual(validateOp(load("valid_add")), []);
});

for (const name of ["extra_field", "unknown_op", "add_without_geometry"]) {
  test(`${name} is rejected`, () => {
    assert.ok(validateOp(load(name)).length > 0, name);
  });
}

test("the schema uses only keywords the validator supports", () => {
  assert.deepEqual(unsupportedKeywords(designOpsSchema), []);
});

test("the guard does find an unsupported keyword", () => {
  assert.deepEqual(unsupportedKeywords({ properties: { a: { type: "string", format: "date" } } }), [
    "#/properties/a/format",
  ]);
});

test("inherited object keys do not slip through", () => {
  const op = load("valid_add") as Record<string, unknown>;
  assert.ok(validateOp(JSON.parse(JSON.stringify({ ...op, constructor: 1 }))).length > 0);
  assert.ok(validateOp(JSON.parse('{"__proto__": 1}')).length > 0);
  const values = { constructor: { v: 1, src: "user" } };
  assert.ok(validateOp({ ...op, values: { constructor: "garbage" } }).length > 0);
  assert.deepEqual(validateOp({ ...op, values }), []);
});

test("type confusion and nulls are rejected", () => {
  const op = load("valid_add") as Record<string, unknown>;
  assert.ok(validateOp({ ...op, heading_deg: "45" }).length > 0);
  assert.ok(validateOp({ ...op, heading_deg: true }).length > 0);
  assert.ok(validateOp({ ...op, note: null }).length > 0);
  assert.ok(validateOp({ ...op, at: "2026-13-45" }).length > 0);
});

test("errors name the missing field", () => {
  assert.match(validateOp(load("add_without_geometry")).join(";"), /geometry_projected/);
});
