// M6-02: Compare's two views share one camera pose and cannot feed back into each other.
import test from "node:test";
import assert from "node:assert/strict";
import { CameraLink, type Pose } from "../../src/yard/hud/camera-link.ts";

const pose = (x: number): Pose => ({ position: [x, 10, 5], target: [x, 0, 0] });

test("moving one view gives the other the same pose, and not the mover", () => {
  const link = new CameraLink();
  const seen: Record<string, Pose[]> = { a: [], b: [] };
  link.add("a", (p) => seen.a!.push(p));
  link.add("b", (p) => seen.b!.push(p));
  link.moved("a", pose(3));
  assert.deepEqual(seen.b, [pose(3)]);
  assert.deepEqual(seen.a, []);
});

test("a view that applies a pose by moving its own camera does not echo it back", () => {
  const link = new CameraLink();
  let echoes = 0;
  link.add("a", () => { echoes += 1; });
  link.add("b", (p) => link.moved("b", p)); // controls report the change they just received
  link.moved("a", pose(1));
  assert.equal(echoes, 0);
});

test("a view added later starts at the current pose, and the pose is copied, not shared", () => {
  const link = new CameraLink();
  const mine = pose(7);
  link.moved("a", mine);
  mine.position[0] = 99;
  let got: Pose | null = null;
  link.add("b", (p) => { got = p; });
  assert.deepEqual(got, pose(7));
});

test("a removed view is no longer updated", () => {
  const link = new CameraLink();
  let n = 0;
  const off = link.add("b", () => { n += 1; });
  off();
  link.moved("a", pose(1));
  assert.equal(n, 0);
});
