// Run with: node --test tests/yard/legacy.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { inferredMaterial } from "../../src/studio/massing.ts";
import { upgradeLegacy } from "../../src/yard/render/legacy.ts";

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

test("a solid material is left alone", () => {
  const solid = new THREE.MeshLambertMaterial({ color: 0x336699 });
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), solid);
  const group = new THREE.Group().add(mesh);
  upgradeLegacy(group);
  assert.equal(mesh.material, solid);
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
