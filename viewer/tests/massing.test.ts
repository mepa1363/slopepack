// Run with: node --test tests/massing.test.ts (Node 22.18+ strips the types). No new dependency.
import test from "node:test";
import assert from "node:assert/strict";
import { buildMassing, counterClockwise, eaveOf, fenceGeometry, heightText, houseGeometry, primaryBuilding }
  from "../src/studio/massing.ts";

const BOX = [[0, 0], [10, 0], [10, 8], [0, 8], [0, 0]];
const flat = () => 0;
const fmt = (v, s) => `${v.toFixed(1)} ± ${s.toFixed(1)} m`;
const ys = g => { const a = g.getAttribute("position"); return Array.from({ length: a.count }, (_, i) => a.getY(i)); };

test("box with a roof: 36 vertices, 54 indices, heights exact", () => {
  const g = houseGeometry(counterClockwise(BOX), [0, 0, 0, 0], 5.9, 9.6);
  assert.equal(g.getAttribute("position").count, 16 + 16 + 4);
  assert.equal(g.getIndex().count, (8 + 8 + 2) * 3);
  assert.equal(Math.min(...ys(g)), 0);
  assert.equal(Math.max(...ys(g)), Math.fround(9.6)); // positions are float32
  assert.equal(ys(g).filter(y => y === Math.fround(5.9)).length, 16); // wall tops (4 x 2) and roof bottoms (4 x 2)
});

test("a roof level with the eave is flat: 20 vertices and the top is the eave", () => {
  const g = houseGeometry(counterClockwise(BOX), [0, 0, 0, 0], 5.9, 5.9);
  assert.equal(g.getAttribute("position").count, 16 + 4);
  assert.equal(Math.max(...ys(g)), Math.fround(5.9));
});

test("the roof top is half the footprint about its centre", () => {
  const g = houseGeometry(counterClockwise(BOX), [0, 0, 0, 0], 5, 8);
  const a = g.getAttribute("position");
  const top = Array.from({ length: a.count }, (_, i) => [a.getX(i), a.getY(i), -a.getZ(i)]).filter(p => p[1] === 8);
  const xs = top.map(p => p[0]), zs = top.map(p => p[2]);
  assert.deepEqual([Math.min(...xs), Math.max(...xs)], [2.5, 7.5]);
  assert.deepEqual([Math.min(...zs), Math.max(...zs)], [2, 6]);
});

test("a clockwise ring is turned counter-clockwise and loses its closing point", () => {
  const ring = counterClockwise([[0, 0], [0, 8], [10, 8], [10, 0], [0, 0]]);
  assert.equal(ring.length, 4);
  assert.deepEqual(ring, [[10, 0], [10, 8], [0, 8], [0, 0]]);
});

test("a synthetic fence: 3 points are 6 vertices and 4 triangles, 1.8 m high", () => {
  const g = fenceGeometry([[0, 0], [5, 0], [5, 5]], 1.8, flat);
  assert.equal(g.getAttribute("position").count, 6);
  assert.equal(g.getIndex().count, 12);
  assert.equal(Math.max(...ys(g)), Math.fround(1.8));
  assert.equal(Math.min(...ys(g)), 0);
});

test("a fence point without ground is dropped", () => {
  const g = fenceGeometry([[0, 0], [5, 0], [9, 9]], 1.8, (x, y) => (y > 8 ? NaN : 0));
  assert.equal(g.getAttribute("position").count, 4);
});

const building = (over = {}) => ({ footprint: 0, status: "inferred", basis: "b", reason: null, lower_roof_m: 5.9,
  upper_roof_m: 9.6, median_m: 7, max_m: 10, sigma_v_m: 0.9243, cells: 100, missing_cells: 0, prov: "structures.building", eave: null, ...over });
const section = (over = {}) => ({ status: "inferred", reason: null, project: "P", acquired: "2020-10-08", vertical_accuracy_m: 0.3,
  vertical_accuracy_source: "s", ground_acquired: "2020-10-08", stale: false, note: null, height_reference: "accepted-ground",
  buildings: [building()], trees: [], fences: [], ...over });
const footprints = [{ polygons: [[BOX]] }];

test("empty trees and fences give empty groups and one house label with sigma and date", () => {
  const m = buildMassing(section(), footprints, flat, fmt);
  assert.equal(m.trees.children.length, 0);
  assert.equal(m.fences.children.length, 0);
  assert.equal(m.house.children.length, 2); // mesh and outline
  assert.equal(m.labels.length, 1);
  assert.match(m.labels[0].text, /lower roof 5\.9 ± 0\.9 m/);
  assert.match(m.labels[0].text, /upper roof 9\.6 ± 0\.9 m/);
  assert.match(m.labels[0].text, /2020-10-08/);
  assert.equal(m.labels[0].tone, "inferred");
});

test("a confirmed eave replaces the estimate and is labelled as confirmed", () => {
  const eave = { value_m: 6.25, sigma_v_m: 0.1, status: "user-confirmed", confirmed: "2026-12-01", estimate_m: 5.9, prov: "structures.eave" };
  const b = building({ eave });
  assert.deepEqual(eaveOf(b), { value: 6.25, sigma: 0.1, confirmed: true });
  const m = buildMassing(section({ buildings: [b] }), footprints, flat, fmt);
  assert.equal(m.labels[0].tone, "confirmed");
  assert.match(m.labels[0].text, /confirmed by you 2026-12-01/);
});

test("two trees are two instances per mesh; a tree off the terrain is reported, not drawn", () => {
  const tree = (x, y) => ({ x, y, height_m: 5, crown_radius_m: 2, sigma_v_m: 0.9, status: "inferred", prov: "structures.tree" });
  const ground = (x, y) => (x > 100 ? NaN : 0);
  const m = buildMassing(section({ trees: [tree(20, 20), tree(25, 5), tree(500, 5)] }), footprints, ground, fmt);
  const [crowns, trunks] = m.trees.children;
  assert.equal(crowns.count, 2);
  assert.equal(trunks.count, 2);
  assert.equal(m.labels.filter(l => l.layer === "trees").length, 2);
  assert.ok(m.notes.some(n => n.includes("1 tree candidate")));
  // crown top is the tree height: centre 5 - 0.4 * 5 = 3 above ground, vertical radius 2
  const e = crowns.instanceMatrix.array;
  assert.equal(e[13], 3);
  assert.equal(e[5], 2);
});

test("a synthetic fence of 1.8 m is drawn and labelled with its status", () => {
  const fence = { id: "f", coords: [[0, 0], [5, 0], [5, 5]], height_m: 1.8, status: "user-confirmed", prov: "structures.fence" };
  const m = buildMassing(section({ fences: [fence] }), footprints, flat, fmt);
  assert.equal(m.fences.children.length, 2);
  assert.equal(m.labels.find(l => l.layer === "fences").tone, "confirmed");
});

test("unknown structures draw the footprint outline and the reason, and nothing numeric", () => {
  const m = buildMassing(section({ status: "unknown", reason: "no accuracy recorded", buildings: [] }), footprints, flat, fmt);
  assert.equal(m.house.children.length, 1);
  assert.equal(m.house.children[0].type, "LineLoop");
  assert.equal(m.labels.length, 1);
  assert.equal(m.labels[0].text, "House height unknown: no accuracy recorded");
  assert.equal(m.trees.children.length + m.fences.children.length, 0);
});

test("a height is never shown without its sigma", () => {
  assert.equal(heightText(5.9, null, fmt), "unknown (no uncertainty recorded)");
  assert.equal(heightText(5.9, 0, fmt), "unknown (no uncertainty recorded)");
  assert.equal(heightText(5.9, 0.9, fmt), "5.9 ± 0.9 m");
});

test("the primary building is the largest one with an estimate", () => {
  const s = section({ buildings: [building({ footprint: 0 }), building({ footprint: 1 }), building({ footprint: 2, status: "unknown" })] });
  assert.equal(primaryBuilding(s, [10, 90, 500]).footprint, 1);
  assert.equal(primaryBuilding(section({ buildings: [] }), []), null);
});
