// Run with: node --test tests/yard/firepit.test.ts. Fire-pit pad (M4-04).
import test from "node:test";
import assert from "node:assert/strict";
import { pitLayout, buildPit, FIRE_PIT_PAD_MARGIN_M } from "../../src/yard/scene/builders/firepit.ts";

const ground = (_x: number, y: number): number => 0.2 * y;

test("the pad is the pit plus 0.3 m and its level is the ground at the centre on a plane", () => {
  const layout = pitLayout({ centre: [0, 5], diameter: 1 }, ground);
  assert.equal(FIRE_PIT_PAD_MARGIN_M, 0.3);
  assert.ok(Math.abs(layout.padRadius - 0.8) < 1e-12);
  assert.ok(Math.abs(layout.padLevel! - 1) < 1e-9);
  const built = buildPit(layout);
  assert.deepEqual(built.parts.map((p) => p.name), ["pad", "wall", "floor", "flame"]);
  const pad = built.parts[0].geometry.getAttribute("position");
  let sum = 0;
  for (let i = 0; i < pad.count; i++) sum += pad.getY(i);
  // The disc is 0.04 m thick and its top sits on the pad level.
  assert.ok(Math.abs(sum / pad.count - (1 - 0.02)) < 1e-5);
});

test("no ground under the pad draws nothing", () => {
  const layout = pitLayout({ centre: [0, 5], diameter: 1 }, () => NaN);
  assert.equal(layout.padLevel, null);
  assert.equal(buildPit(layout).parts.length, 0);
});
