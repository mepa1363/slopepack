// M2-11b: render-only height exaggeration. The scene's up axis is scaled; numbers and picks are not.
import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { buildGroundMirror, pickGround } from "../../src/yard/interact/raycast.ts";
import { createWorld, setExaggeration, pickWorld } from "../../src/yard/render/exaggeration.ts";
import { heightsTag } from "../../src/yard/hud/copy.ts";
import { planeTerrain } from "./terrain.test.ts";

test("at 1.5x a ray straight down at (3, 7) still returns z = 1.400", () => {
  const mirror = buildGroundMirror(planeTerrain());
  const world = createWorld();
  setExaggeration(world, 1.5);
  assert.equal(world.scale.y, 1.5);
  const hit = pickWorld(mirror, world, { x: 3, y: 1e4, z: -7 }, { x: 0, y: -1, z: 0 })!;
  assert.ok(hit);
  assert.ok(Math.abs(hit.h - 1.4) <= 0.001, String(hit.h));
  assert.ok(Math.abs(hit.x - 3) < 1e-4 && Math.abs(hit.y - 7) < 1e-4);
});

test("an oblique ray aimed at the exaggerated ground point returns the true ground point", () => {
  const mirror = buildGroundMirror(planeTerrain());
  const world = createWorld();
  setExaggeration(world, 2);
  // The ground at (3, 7) is drawn at height 1.4 * 2 = 2.8.
  const origin = { x: 1, y: 8, z: -3 }, target = { x: 3, y: 2.8, z: -7 };
  const dir = { x: target.x - origin.x, y: target.y - origin.y, z: target.z - origin.z };
  const hit = pickWorld(mirror, world, origin, dir)!;
  assert.ok(hit);
  assert.ok(Math.abs(hit.x - 3) < 1e-4 && Math.abs(hit.y - 7) < 1e-4 && Math.abs(hit.h - 1.4) < 1e-4, JSON.stringify(hit));
  // Without dividing it out, the same ray would land elsewhere.
  const naive = pickGround(mirror, origin, dir)!;
  assert.ok(Math.abs(naive.h - 1.4) > 0.01 || Math.abs(naive.y - 7) > 0.01);
});

test("1x is the default and changes nothing; only 1, 1.5 and 2 are accepted", () => {
  const world = createWorld();
  assert.equal(world.scale.y, 1);
  assert.throws(() => setExaggeration(world, 3));
  assert.ok(world instanceof THREE.Group);
});

test("the corner tag names the factor and is absent at 1x", () => {
  assert.equal(heightsTag(1), null);
  assert.equal(heightsTag(1.5), "heights × 1.5");
  assert.equal(heightsTag(2), "heights × 2");
});
