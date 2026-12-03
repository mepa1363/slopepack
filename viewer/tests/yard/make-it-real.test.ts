// M7-02: the Make it real panel's state machine (UI doc 5.16). Every arrow in the diagram, and nothing else.
import test from "node:test";
import assert from "node:assert/strict";
import { reduce, initial, priceText, type MakeItRealState } from "../../src/yard/hud/make-it-real.ts";

const info = { requestSha256: "a".repeat(64), priceMicrousd: 50_000, picturesLeft: 9 };

test("idle goes to confirm and back with Not now", () => {
  const s1 = reduce(initial, { type: "open", info });
  assert.deepEqual(s1, { name: "confirm", info });
  assert.deepEqual(reduce(s1, { type: "cancel" }), initial);
});

test("confirm goes to making only on Make the picture, and making to done on a result", () => {
  const making = reduce({ name: "confirm", info }, { type: "start" });
  assert.deepEqual(making, { name: "making", info });
  const done = reduce(making, { type: "result", image: "images/x.png" });
  assert.deepEqual(done, { name: "done", info, image: "images/x.png" });
});

test("making can fail to the error state, which retries to confirm", () => {
  const err = reduce({ name: "making", info }, { type: "fail", reason: "The picture service did not answer." });
  assert.deepEqual(err, { name: "error", info, reason: "The picture service did not answer." });
  assert.deepEqual(reduce(err, { type: "again" }), { name: "confirm", info });
});

test("done goes to confirm with Try another picture", () => {
  const done: MakeItRealState = { name: "done", info, image: "images/x.png" };
  assert.deepEqual(reduce(done, { type: "again" }), { name: "confirm", info });
});

test("changing the option resets every state to idle", () => {
  for (const s of [
    { name: "confirm", info },
    { name: "making", info },
    { name: "done", info, image: "i" },
    { name: "error", info, reason: "r" },
  ] as MakeItRealState[]) {
    assert.deepEqual(reduce(s, { type: "optionChanged" }), initial);
  }
});

test("an event that is not an arrow from this state changes nothing", () => {
  assert.equal(reduce(initial, { type: "start" }), initial);
  const making: MakeItRealState = { name: "making", info };
  assert.equal(reduce(making, { type: "cancel" }), making);
  assert.equal(reduce(making, { type: "open", info }), making);
});

test("the price is shown in dollars from microdollars, never rounded down to zero", () => {
  assert.equal(priceText(50_000), "$0.05");
  assert.equal(priceText(0), "free");
  assert.equal(priceText(1), "less than $0.01");
});
