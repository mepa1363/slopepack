// Run with: node --test tests/yard/legacy.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { inferredMaterial } from "../../src/yard/scene/massing.ts";
import { castsShadow, upgradeLegacy } from "../../src/yard/render/legacy.ts";

const isNode = (m: unknown): boolean => (m as { isNodeMaterial?: boolean }).isNodeMaterial === true;

test("an estimate's hatch survives the move to node materials", () => {
  const group = new THREE.Group();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), inferredMaterial(0x888888));
  group.add(mesh);
  upgradeLegacy(group);
  const m = mesh.material as THREE.Material & { maskNode: unknown };
  assert.equal(isNode(m), true);
  assert.equal(m.maskNode !== null, true);
  assert.equal(m.transparent, true);
  assert.equal(m.opacity, 0.6);
});

test("a solid Lambert material becomes a banded node material with the same colour, side and opacity", () => {
  const solid = new THREE.MeshLambertMaterial({ color: 0x336699, side: THREE.DoubleSide });
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), solid);
  const group = new THREE.Group().add(mesh);
  upgradeLegacy(group);
  const m = mesh.material as unknown as THREE.MeshToonMaterial;
  assert.equal(isNode(m), true);
  assert.equal((m as unknown as { isMeshToonNodeMaterial?: boolean }).isMeshToonNodeMaterial, true);
  assert.equal(m.color.getHex(), 0x336699);
  assert.equal(m.side, THREE.DoubleSide);
  assert.equal(m.transparent, false);
  assert.ok(m.gradientMap, "banded: a 3-step gradient map");
  assert.equal((m.gradientMap!.image as { width: number }).width, 3);
});

test("materials that are not Lambert (lines, basic overlays) are left alone", () => {
  const basic = new THREE.MeshBasicMaterial({ color: 0xff2d55 });
  const mesh = new THREE.Mesh(new THREE.SphereGeometry(1), basic);
  upgradeLegacy(new THREE.Group().add(mesh));
  assert.equal(mesh.material, basic);
});

test("sized points become instanced sprites with the same count and parent", () => {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(new Array(15).fill(0).map((_, i) => i), 3));
  const points = new THREE.Points(geometry, new THREE.PointsMaterial({ size: 7, sizeAttenuation: false }));
  points.name = "spots";
  const group = new THREE.Group().add(points);
  upgradeLegacy(group);
  assert.equal(group.children.length, 1);
  const [sprite] = group.children as THREE.Sprite[];
  assert.equal(sprite.isSprite, true);
  assert.equal(sprite.count, 5);
  assert.equal(sprite.name, "spots");
  assert.equal(isNode(sprite.material), true);
});

test("the node material keeps the hatch tag, so a leftover can be detected", () => {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), inferredMaterial(0x888888));
  upgradeLegacy(new THREE.Group().add(mesh));
  assert.equal((mesh.material as THREE.Material).userData.hatch, true);
});

test("a hatched material inside a material array is upgraded too", () => {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), [inferredMaterial(0x888888), inferredMaterial(0x444444)]);
  upgradeLegacy(new THREE.Group().add(mesh));
  assert.equal((mesh.material as THREE.Material[]).every(isNode), true);
});

test("a hatched material that cannot be upgraded is an error, never a silent solid", () => {
  const line = new THREE.Line(new THREE.BufferGeometry(), inferredMaterial(0x888888));
  assert.throws(() => upgradeLegacy(new THREE.Group().add(line)), /hatch/);
});

test("points with no positions are dropped, not turned into an empty sprite", () => {
  const empty = new THREE.Points(new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute([], 3)),
    new THREE.PointsMaterial({ size: 7, sizeAttenuation: false }));
  const group = new THREE.Group().add(empty);
  upgradeLegacy(group);
  assert.equal(group.children.length, 0);
});

test("after banding, opaque solids cast shadows and translucent estimates and unlit overlays do not", () => {
  const solid = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshLambertMaterial({ color: 0x336699 }));
  const estimate = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), inferredMaterial(0x888888));
  const overlay = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshBasicMaterial({ color: 0xff2d55 }));
  upgradeLegacy(new THREE.Group().add(solid, estimate, overlay));
  assert.equal(castsShadow(solid.material as THREE.Material), true);
  assert.equal(castsShadow(estimate.material as THREE.Material), false);
  assert.equal(castsShadow(overlay.material as THREE.Material), false);
});

test("a Lambert material the pass cannot carry over is refused, not silently changed", () => {
  const textured = new THREE.MeshLambertMaterial({ color: 0xffffff, map: new THREE.Texture() });
  assert.throws(() => upgradeLegacy(new THREE.Group().add(new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), textured))));
});

test("a hemisphere light becomes a flat ambient light of the mean colour and the same intensity", () => {
  const root = new THREE.Group();
  root.add(new THREE.HemisphereLight(0xffffff, 0x000000, 1.1));
  upgradeLegacy(root);
  const lights = root.children;
  assert.equal(lights.length, 1);
  const a = lights[0] as THREE.AmbientLight;
  assert.equal(a.isAmbientLight, true);
  assert.equal(a.intensity, 1.1);
  assert.ok(Math.abs(a.color.r - 0.5) < 1e-9);
});
