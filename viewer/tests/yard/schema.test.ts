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
