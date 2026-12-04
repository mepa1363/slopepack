// Run with: node --test tests/yard/fence.test.ts. Fence panels (M4-04).
import test from "node:test";
import assert from "node:assert/strict";
import { fenceLayout, buildFence } from "../../src/yard/scene/builders/fence.ts";

const height = 1.8;
const ground = (_x: number, y: number): number => 0.2 * y;
const input = { line: [[0, 0], [0, 10]] as [number, number][], height, follow: "step" as const, panelM: 2.4 };

test("a step fence on z = 0.2·y is five panels, four of 2.4 m and one of 0.4 m, each with a level top", () => {
  const layout = fenceLayout(input, ground);
  assert.equal(layout.panels.length, 5);
  const lengths = layout.panels.map((p) => p.length);
  assert.ok(Math.abs(lengths[0] - 2.4) < 1e-9);
  assert.ok(Math.abs(lengths[1] - 2.4) < 1e-9);
  assert.ok(Math.abs(lengths[2] - 2.4) < 1e-9);
  assert.ok(Math.abs(lengths[3] - 2.4) < 1e-9);
  assert.ok(Math.abs(lengths[4] - 0.4) < 1e-9);

  // Panel 1 runs y = 0..2.4. The uphill post is at y = 2.4, ground 0.48, top 2.28.
  assert.deepEqual(layout.panels[0].a, [0, 0]);
  assert.ok(Math.abs(layout.panels[0].b[0]) < 1e-9 && Math.abs(layout.panels[0].b[1] - 2.4) < 1e-9);
  assert.ok(Math.abs(layout.panels[0].top! - 2.28) < 1e-9);
  // The other panels, from the uphill post of each: 0.96, 1.44, 1.92 and 2.0, plus height.
  const tops = [2.76, 3.24, 3.72, 3.8];
  tops.forEach((top, i) => assert.ok(Math.abs(layout.panels[i + 1].top! - top) < 1e-9));

  const built = buildFence(input, layout);
  assert.equal(built.parts.length, 5);
  built.parts.forEach((part, i) => {
    const pos = part.geometry.getAttribute("position");
    const top = layout.panels[i].top!;
    // Positions are float32. 1e-6 still separates the level top from the ground under it.
    let atTop = 0;
    for (let v = 0; v < pos.count; v++) if (Math.abs(pos.getY(v) - top) < 1e-6) atTop++;
    assert.equal(atTop, pos.count / 2, `panel ${i + 1} top is not level`);
  });
});

test("a rake fence stays height above the ground at both ends", () => {
  const rake = { ...input, follow: "rake" as const };
  const layout = fenceLayout(rake, ground);
  assert.equal(layout.panels.length, 5);
  assert.equal(layout.panels[0].top, null);
  const built = buildFence(rake, layout);
  const pos = built.parts[0].geometry.getAttribute("position");
  // vertex 1 is the top at the start (y = 0); the last vertex is the top at the uphill end of panel 1
  assert.ok(Math.abs(pos.getY(1) - height) < 1e-6);
  assert.ok(Math.abs(pos.getY(pos.count - 1) - (0.2 * 2.4 + height)) < 1e-6);
});

test("unknown ground at a post leaves that panel without a top", () => {
  const g = (_x: number, y: number): number => (y < 5 ? 0.2 * y : NaN);
  const layout = fenceLayout(input, g);
  assert.ok(Math.abs(layout.panels[0].top! - 2.28) < 1e-9);
  assert.equal(layout.panels[2].top, null);
  assert.equal(buildFence(input, layout).parts.length, 2);
});
