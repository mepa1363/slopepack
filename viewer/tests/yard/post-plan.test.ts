// M9-02: the post pipeline's node list per look and quality tier. Pure data, so Node tests it.
// The plan row: on the low tier the list holds neither TRAA nor SSR.
import test from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_LOOK, TRAA_SETTLE_FRAMES, postNodes, stylizedOutline } from "../../src/yard/render/post-plan.ts";

test("stylized is the default look", () => {
  assert.equal(DEFAULT_LOOK, "stylized");
});

test("the low tier has neither TRAA nor SSR, in either look", () => {
  for (const look of ["stylized", "realistic"] as const) {
    assert.deepEqual(postNodes(look, "low"), ["scene", "mask", "outline"]);
  }
});

test("stylized medium and high keep GTAO and SMAA", () => {
  for (const tier of ["medium", "high"] as const) {
    assert.deepEqual(postNodes("stylized", tier), ["scene", "gtao", "mask", "outline", "smaa"]);
  }
});

test("realistic medium adds TRAA in place of SMAA; SSR only on high", () => {
  assert.deepEqual(postNodes("realistic", "medium"), ["scene", "gtao", "velocity", "traa", "mask", "outline"]);
  assert.deepEqual(postNodes("realistic", "high"), ["scene", "gtao", "ssr", "velocity", "traa", "mask", "outline"]);
});

test("the stylized outline pass is off when the look is realistic", () => {
  assert.equal(stylizedOutline("realistic"), false);
  assert.equal(stylizedOutline("stylized"), true);
});

test("TRAA settle frames are a positive integer", () => {
  assert.ok(Number.isInteger(TRAA_SETTLE_FRAMES) && TRAA_SETTLE_FRAMES > 0);
});
