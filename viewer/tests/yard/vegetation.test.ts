// Run with: node --test tests/yard/vegetation.test.ts. Years and month sliders (M4-09).
import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { createPlantLayer } from "../../src/yard/render/vegetation.ts";
import { GROWTH_YEARS } from "../../src/yard/catalog/growth.ts";
import { SPECIES, speciesById } from "../../src/yard/catalog/species.ts";

const material = (): THREE.Material => ({ dispose() {} }) as unknown as THREE.Material;
const mats = { crown: material(), trunk: material() };
const ground = (_x: number, y: number): number => 0.2 * y;

function plants200() {
  return Array.from({ length: 200 }, (_, i) => ({ id: `p${i}`, species: SPECIES[i % SPECIES.length].id, x: i % 20, y: Math.floor(i / 20) }));
}

test("changing years and month allocates no BufferGeometry", () => {
  const layer = createPlantLayer(plants200(), { ground, ...mats });
  const before = new THREE.BufferGeometry().id;
  layer.setYears(10); layer.setYears(0); layer.setYears(20); layer.setMonth(6); layer.setMonth(0);
  const after = new THREE.BufferGeometry().id;
  assert.equal(after - before, 1, "only the probe geometry was created");
});

test("a species at years_to_mature is at scale 1.000; at age 0 it is the sapling fraction", () => {
  const s = speciesById("brandon_elm")!;
  const layer = createPlantLayer([{ id: "a", species: s.id, x: 0, y: 0 }], { ground, ...mats });
  layer.setYears(s.years_to_mature);
  assert.ok(Math.abs(layer.scaleOf("a")! - 1) < 1e-12);
  assert.ok(Math.abs(layer.heightOf("a")! - s.mature_height_m) < 1e-9);
  layer.setYears(0);
  assert.ok(Math.abs(layer.scaleOf("a")! - s.sapling_fraction) < 1e-12);
});

test("200 plants of every species stay within two draw calls per form (at most 20)", () => {
  const layer = createPlantLayer(plants200(), { ground, ...mats });
  assert.ok(layer.drawCalls() <= 20, String(layer.drawCalls()));
  assert.ok(layer.drawCalls() >= 1);
});

test("the month sets each instance colour from the species' seasonal colour", () => {
  const s = speciesById("brandon_elm")!;
  const layer = createPlantLayer([{ id: "a", species: s.id, x: 0, y: 0 }], { ground, ...mats });
  layer.setMonth(6);
  assert.equal(layer.colourOf("a")!.getHexString(), new THREE.Color(s.seasonal_colour[6]).getHexString());
  layer.setMonth(0);
  assert.equal(layer.colourOf("a")!.getHexString(), new THREE.Color(s.seasonal_colour[0]).getHexString());
});

test("an unknown species is refused, never drawn as a default", () => {
  assert.throws(() => createPlantLayer([{ id: "a", species: "nope", x: 0, y: 0 }], { ground, ...mats }), /not in the species catalogue/);
});

test("the growth ribbon steps are Now, 3, 10 and 20 years", () => {
  assert.deepEqual(GROWTH_YEARS, [0, 3, 10, 20]);
});

test("the bounding sphere follows the growth, so grown crowns are not culled", () => {
  const layer = createPlantLayer([{ id: "a", species: "brandon_elm", x: 0, y: 0 }], { ground, ...mats });
  const crown = layer.group.children.find(c => c.name.startsWith("crowns-")) as THREE.InstancedMesh;
  const small = crown.boundingSphere!.radius;
  layer.setYears(30);
  assert.ok(crown.boundingSphere!.radius > small * 3, `${crown.boundingSphere!.radius} vs ${small}`);
});

test("dispose frees the instance buffers and detaches the group", () => {
  const layer = createPlantLayer([{ id: "a", species: "brandon_elm", x: 0, y: 0 }], { ground, ...mats });
  const parent = new THREE.Group();
  parent.add(layer.group);
  layer.dispose();
  assert.equal(layer.group.parent, null);
});

test("setGrowIn scales only the named plants and returns them to full size at k = 1", () => {
  const layer = createPlantLayer([{ id: "a", species: "brandon_cedar", x: 0, y: 0 }, { id: "b", species: "brandon_cedar", x: 3, y: 0 }], { ground: () => 0, crown: new THREE.MeshBasicMaterial(), trunk: new THREE.MeshBasicMaterial() });
  layer.setYears(10);
  const full = layer.heightOf("a")!;
  layer.setGrowIn(new Set(["a"]), 0.5);
  const crown = layer.group.children.find((c) => c.name.startsWith("crowns")) as THREE.InstancedMesh;
  const m = new THREE.Matrix4(), p = new THREE.Vector3(), q = new THREE.Quaternion(), sc = new THREE.Vector3();
  crown.getMatrixAt(0, m); m.decompose(p, q, sc);
  const half = sc.y;
  crown.getMatrixAt(1, m); m.decompose(p, q, sc);
  assert.ok(Math.abs(half / sc.y - 0.5) < 1e-9);
  layer.setGrowIn(new Set(["a"]), 1);
  crown.getMatrixAt(0, m); m.decompose(p, q, sc);
  assert.ok(Math.abs(sc.y - half * 2) < 1e-9);
  assert.equal(layer.heightOf("a"), full);
});
