import test from "node:test";
import assert from "node:assert/strict";
import { createMeasureTool } from "../src/studio/measure3d.ts";

const hit = (x: number, y: number) => ({ x, y, h: 0 });

test("click one sets A, click two measures, click three starts again, cancel clears", () => {
  let calls = 0;
  const tool = createMeasureTool({ measure: () => { calls++; return { status: "unknown", reason: "x" }; }, onChange: () => {} });
  assert.equal(tool.state.active, false);
  tool.toggle();
  assert.equal(tool.state.active, true);
  tool.click(hit(1, 2));
  assert.deepEqual(tool.state.a, hit(1, 2));
  assert.equal(tool.state.b, null);
  tool.click(hit(3, 4));
  assert.equal(calls, 1);
  assert.ok(tool.state.result);
  tool.click(hit(5, 6));
  assert.deepEqual(tool.state.a, hit(5, 6));
  assert.equal(tool.state.b, null);
  assert.equal(tool.state.result, null);
  tool.cancel();
  assert.equal(tool.state.active, false);
  assert.equal(tool.state.a, null);
});
