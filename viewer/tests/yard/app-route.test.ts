// `?ui=yard` is the only switch into the Yard app (APP-01). Exact strings in, exact answers out.
import test from "node:test";
import assert from "node:assert/strict";
import { isYardUi } from "../../src/yard/app/route.ts";

test("only ui=yard selects the Yard app", () => {
  assert.equal(isYardUi("?ui=yard"), true);
  assert.equal(isYardUi("?ui=yard&renderer=webgl"), true);
  assert.equal(isYardUi("?renderer=webgl&ui=yard"), true);
  assert.equal(isYardUi("?ui=Yard"), false);
  assert.equal(isYardUi(""), false);
  assert.equal(isYardUi("?ui=studio"), false);
  assert.equal(isYardUi("?ui=yardx"), false);
});
