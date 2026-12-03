// SURF-compare: plan geometry for the Compare views and the ghost outline. Exact answers.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import type { Doc } from "../../src/yard/doc/document.ts";
import { CameraLink } from "../../src/yard/hud/camera-link.ts";
import { ghostSegments, panBy, planOrigin, planRings, poseToViewBox, zoomBy } from "../../src/yard/app/surfaces/compare/plan.ts";

const BEFORE = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/chat/before.json", import.meta.url), "utf8")) as Doc;
const near = (a: number, b: number): void => assert.ok(Math.abs(a - b) < 1e-9, `${a} vs ${b}`);

test("the plan origin is the centre of the bounding box of every item", () => {
  const [x, y] = planOrigin(BEFORE);
  near(x, 705025);
  near(y, 5659030);
});

test("rings are local: east is x, north is minus y; other options are left out", () => {
  const origin = planOrigin(BEFORE);
  const [ring] = planRings(BEFORE, "A", origin);
  near(ring![0]![0], -2.1048);
  near(ring![0]![1], 2.4);
  assert.equal(planRings(BEFORE, "B", origin).length, 0);
});

test("a pose maps to a view box: target is the centre, height above is the half height", () => {
  assert.equal(poseToViewBox({ position: [1, 10, 2], target: [1, 0, 2] }, 2), "-19 -8 40 20");
});

test("pan and zoom move the pose; linked views get the same view box", () => {
  const link = new CameraLink();
  const boxes: Record<string, string> = {};
  for (const id of ["A", "B"]) link.add(id, (p) => { boxes[id] = poseToViewBox(p, 2); });
  const start = { position: [0, 10, 0] as [number, number, number], target: [0, 0, 0] as [number, number, number] };
  link.moved("A", panBy(start, 3, -4));
  assert.equal(boxes.B, "-17 -14 40 20");
  link.moved("A", zoomBy(start, 0.5));
  assert.equal(boxes.B, "-10 -5 20 10");
});

test("the ghost outline is one closed ring per added or changed item, flat at the lift", () => {
  const origin = planOrigin(BEFORE);
  const seg = ghostSegments({ doc: BEFORE, added: [], changed: ["d".repeat(32)], removed: [] }, origin, 0.05);
  assert.equal(seg.length, 24);
  for (let i = 1; i < 24; i += 3) assert.equal(seg[i], Math.fround(0.05));
  assert.ok(Math.abs(seg[0]! + 2.1048) < 1e-5 && Math.abs(seg[2]! - 2.4) < 1e-5); // float32
  assert.equal(ghostSegments({ doc: BEFORE, added: [], changed: [], removed: ["d".repeat(32)] }, origin, 0.05).length, 0);
});

test("a ground function drapes each vertex: height plus lift, at the vertex's east and north", () => {
  const seg = ghostSegments({ doc: BEFORE, added: [], changed: ["d".repeat(32)], removed: [] }, [705025, 5659030], 0.1, (x, north) => 10 + x + north / 100);
  // first vertex: local east -2.1048, north -2.4 -> y = 0.1 + 10 - 2.1048 - 0.024 = 7.9712
  assert.ok(Math.abs(seg[1]! - 7.9712) < 1e-4, String(seg[1]));
  assert.equal(seg.length, 24);
});
