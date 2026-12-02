// Run with: node --test tests/massing.test.ts (Node 22.18+ strips the types). No new dependency.
import * as THREE from "three";
import test from "node:test";
import assert from "node:assert/strict";
import { buildMassing, counterClockwise, declutterLabels, eaveOf, fenceGeometry, heightText, primaryBuilding, roofGeometry, treesToDraw, wallGeometry }
  from "../src/yard/scene/massing.ts";
import { fenceLayerState, groundSigmaText, isNeighbourTree, treeNote, type Format } from "../src/studio/structures-view.ts";
import type { PackBuilding, PackFence, PackTree, Point, Structures } from "../src/pack.ts";

const BOX: Point[] = [[0, 0], [10, 0], [10, 8], [0, 8], [0, 0]];
const flat = (): number => 0;
const fmt: Format = (v, s) => `${v.toFixed(1)} ± ${s.toFixed(1)} m`;
const f32 = Math.fround; // positions are float32
const ys = (g: THREE.BufferGeometry): number[] => {
  const a = g.getAttribute("position");
  return Array.from({ length: a.count }, (_, i) => a.getY(i));
};
const count = (g: THREE.BufferGeometry): number => g.getAttribute("position").count;
const indices = (g: THREE.BufferGeometry): number => g.getIndex()!.count;

test("walls of a box: 16 vertices, 24 indices, from the ground to the eave", () => {
  const g = wallGeometry(counterClockwise(BOX), [0, 0, 0, 0], 5.9);
  assert.equal(count(g), 16);
  assert.equal(indices(g), 24);
  assert.equal(Math.min(...ys(g)), 0);
  assert.equal(Math.max(...ys(g)), f32(5.9));
});

test("a roof block over a box: 20 vertices, 30 indices, from the eave to the upper roof", () => {
  const g = roofGeometry(counterClockwise(BOX), 5.9, 9.6);
  assert.equal(count(g), 16 + 4);
  assert.equal(indices(g), (8 + 2) * 3);
  assert.equal(Math.min(...ys(g)), f32(5.9));
  assert.equal(Math.max(...ys(g)), f32(9.6));
});

test("a roof level with the eave is a flat cap: 4 vertices, 2 triangles, at the eave", () => {
  const g = roofGeometry(counterClockwise(BOX), 5.9, 5.9);
  assert.equal(count(g), 4);
  assert.equal(indices(g), 6);
  assert.equal(Math.max(...ys(g)), f32(5.9));
});

test("the roof top is half the footprint about its centre", () => {
  const g = roofGeometry(counterClockwise(BOX), 5, 8);
  const a = g.getAttribute("position");
  const top = Array.from({ length: a.count }, (_, i) => [a.getX(i), a.getY(i), -a.getZ(i)]).filter(p => p[1] === 8);
  const xs = top.map(p => p[0]), zs = top.map(p => p[2]);
  assert.deepEqual([Math.min(...xs), Math.max(...xs)], [2.5, 7.5]);
  assert.deepEqual([Math.min(...zs), Math.max(...zs)], [2, 6]);
});

test("a clockwise ring is turned counter-clockwise and loses its closing point", () => {
  const ring = counterClockwise([[0, 0], [0, 8], [10, 8], [10, 0], [0, 0]]);
  assert.deepEqual(ring, [[10, 0], [10, 8], [0, 8], [0, 0]]);
});

test("a synthetic fence: 3 points are 6 vertices and 4 triangles, 1.8 m high", () => {
  const g = fenceGeometry([[0, 0], [5, 0], [5, 5]], 1.8, flat);
  assert.equal(count(g), 6);
  assert.equal(indices(g), 12);
  assert.equal(Math.max(...ys(g)), f32(1.8));
  assert.equal(Math.min(...ys(g)), 0);
});

test("a fence point without ground is dropped", () => {
  const g = fenceGeometry([[0, 0], [5, 0], [9, 9]], 1.8, (_x, y) => (y > 8 ? NaN : 0));
  assert.equal(count(g), 4);
});

const building = (over: Partial<PackBuilding> = {}): PackBuilding => ({ footprint: 0, status: "inferred", basis: "b", reason: null,
  lower_roof_m: 5.9, upper_roof_m: 9.6, median_m: 7, max_m: 10, sigma_v_m: 0.9243, cells: 100, missing_cells: 0,
  prov: "structures.building", eave: null, ...over });
const section = (over: Partial<Structures> = {}): Structures => ({ status: "inferred", reason: null, project: "P",
  acquired: "2020-10-08", vertical_accuracy_m: 0.3, vertical_accuracy_source: "s", ground_acquired: "2020-10-08", stale: false,
  note: null, height_reference: "accepted-ground", buildings: [building()], trees: [], fences: [], ...over });
const footprints = [{ polygons: [[BOX]] }];
const meshes = (g: THREE.Group): THREE.Mesh[] => g.children.filter((c): c is THREE.Mesh => c instanceof THREE.Mesh);

test("empty trees and fences give empty groups and one house label with sigma, date and the schematic note", () => {
  const m = buildMassing(section(), footprints, flat, fmt);
  assert.equal(m.trees.children.length, 0);
  assert.equal(m.fences.children.length, 0);
  assert.equal(m.house.children.length, 4); // walls and roof, each with an outline
  assert.equal(m.labels.length, 1);
  assert.equal(
    m.labels[0].text,
    "House, roof shape schematic, estimated · lower roof 5.9 ± 0.9 m · upper roof 9.6 ± 0.9 m · surface model 2020-10-08",
  );
  assert.equal(m.labels[0].tone, "inferred");
});

test("walls and roof are separate meshes; both are hatched while the heights are estimates", () => {
  const [walls, roof] = meshes(buildMassing(section(), footprints, flat, fmt).house);
  assert.equal(count(walls.geometry), 16);
  assert.equal(count(roof.geometry), 20);
  const hatched = (mesh: THREE.Mesh): boolean => (mesh.material as THREE.Material).transparent;
  assert.equal(hatched(walls) && hatched(roof), true);
  assert.equal((walls.material as THREE.Material).userData.hatch, true);
  assert.equal((roof.material as THREE.Material).userData.hatch, true);
});

test("a confirmed eave makes only the walls solid; the roof stays hatched; the label says so", () => {
  const eave = { value_m: 6.25, sigma_v_m: 0.1, status: "user-confirmed" as const, confirmed: "2026-12-01", estimate_m: 5.9, prov: "structures.eave" };
  const b = building({ eave });
  assert.deepEqual(eaveOf(b), { value: 6.25, sigma: 0.1, confirmed: true });
  const m = buildMassing(section({ buildings: [b] }), footprints, flat, fmt);
  const [walls, roof] = meshes(m.house);
  assert.equal((walls.material as THREE.Material).transparent, false);
  assert.equal((roof.material as THREE.Material).transparent, true);
  assert.equal(m.labels[0].tone, "confirmed");
  assert.equal(
    m.labels[0].text,
    "House, roof shape schematic · eave 6.3 ± 0.1 m, confirmed by you 2026-12-01 · upper roof 9.6 ± 0.9 m, estimated 2020-10-08",
  );
});

const tree = (x: number, y: number): PackTree => ({ x, y, height_m: 5, crown_radius_m: 2, sigma_v_m: 0.9, status: "inferred", prov: "structures.tree" });

test("two trees are two instances per mesh; a tree off the terrain is reported, not drawn", () => {
  const ground = (x: number): number => (x > 100 ? NaN : 0);
  const m = buildMassing(section({ trees: [tree(20, 20), tree(25, 5), tree(500, 5)] }), footprints, ground, fmt);
  const [crowns, trunks] = m.trees.children as THREE.InstancedMesh[];
  assert.equal(crowns.count, 2);
  assert.equal(trunks.count, 2);
  assert.equal(m.labels.filter(l => l.layer === "trees").length, 2);
  assert.deepEqual(m.notes, ["1 tree candidate(s) lie outside the terrain and are not drawn."]);
  // crown top is the tree height: centre 5 - 0.4 * 5 = 3 above ground, vertical radius 2
  const e = crowns.instanceMatrix.array;
  assert.equal(e[13], 3);
  assert.equal(e[5], 2);
});

test("a tree label states the height with sigma and says the crown size is not measured", () => {
  const m = buildMassing(section({ trees: [tree(20, 20)] }), footprints, flat, fmt);
  assert.equal(m.labels.find(l => l.layer === "trees")!.text, "Tree candidate, estimated · 5.0 ± 0.9 m · crown size not measured · 2020-10-08");
});

test("trees beyond the label cap are drawn and the notes say how many have no label", () => {
  const trees = Array.from({ length: 8 }, (_, i) => tree(20 + 5 * i, 20)); // 5 m apart: no overlap
  const m = buildMassing(section({ trees }), footprints, flat, fmt);
  assert.equal(m.labels.filter(l => l.layer === "trees").length, 6);
  assert.deepEqual(m.notes, ["2 more tree candidates are drawn without a label."]);
});

const fence = (over: Partial<PackFence> = {}): PackFence => ({ id: "f", coords: [[0, 0], [5, 0], [5, 5]], height_m: 1.8,
  sigma_v_m: 0.1, dated: "2026-12-01", status: "user-confirmed", prov: "structures.fence", ...over });

test("a synthetic confirmed fence is drawn and labelled with value, sigma and date", () => {
  const m = buildMassing(section({ fences: [fence()] }), footprints, flat, fmt);
  assert.equal(m.fences.children.length, 2);
  const label = m.labels.find(l => l.layer === "fences")!;
  assert.equal(label.tone, "confirmed");
  assert.equal(label.text, "Fence, user-confirmed 2026-12-01 · height 1.8 ± 0.1 m");
});

test("a fence without a recorded sigma says so instead of showing a bare number", () => {
  const m = buildMassing(section({ fences: [fence({ sigma_v_m: null, dated: null, status: "inferred" })] }), footprints, flat, fmt);
  assert.equal(m.labels.find(l => l.layer === "fences")!.text, "Fence, inferred · height 1.8 m (uncertainty not recorded)");
});

test("unknown structures draw the footprint outline and the reason, and nothing numeric", () => {
  const m = buildMassing(section({ status: "unknown", reason: "no accuracy recorded", buildings: [] }), footprints, flat, fmt);
  assert.equal(m.house.children.length, 1);
  assert.equal(m.house.children[0].type, "LineLoop");
  assert.equal(m.labels.length, 1);
  assert.equal(m.labels[0].text, "House height unknown: no accuracy recorded");
  assert.equal(m.trees.children.length + m.fences.children.length, 0);
});

test("an unknown building is outlined and its reason is a note, numbered from 1", () => {
  const unknown = building({ footprint: 1, status: "unknown", reason: "only 3 of 40 footprint cells have data",
    lower_roof_m: null, upper_roof_m: null, median_m: null, max_m: null, sigma_v_m: null, prov: null });
  const far: { polygons: Point[][][] } = { polygons: [[[[20, 20], [30, 20], [30, 30], [20, 30], [20, 20]]]] };
  const m = buildMassing(section({ buildings: [building(), unknown] }), [...footprints, far], flat, fmt);
  assert.deepEqual(m.notes, ["Building 2: only 3 of 40 footprint cells have data."]);
  assert.equal(m.house.children.filter(c => c.type === "LineLoop").length, 1);
});

test("a height is never shown without its sigma", () => {
  assert.equal(heightText(5.9, null, fmt), "unknown (no uncertainty recorded)");
  assert.equal(heightText(5.9, 0, fmt), "unknown (no uncertainty recorded)");
  assert.equal(heightText(5.9, 0.9, fmt), "5.9 ± 0.9 m");
});

test("the primary building is the largest one with an estimate", () => {
  const unknown = building({ footprint: 2, status: "unknown" });
  const s = section({ buildings: [building({ footprint: 0 }), building({ footprint: 1 }), unknown] });
  assert.equal(primaryBuilding(s, [10, 90, 500])!.footprint, 1);
  assert.equal(primaryBuilding(section({ buildings: [] }), []), null);
});

const decided = (x: number, y: number, over: Partial<PackTree>): PackTree => ({ ...tree(x, y), ...over });

test("trees to draw: removed never; a centre off the parcel is hidden unless you show it or confirmed it", () => {
  const trees = [
    decided(0, 0, {}),
    decided(10, 0, { outside_parcel_m: 1.3, parcel_sigma_h_m: 0.3 }),
    decided(20, 0, { outside_parcel_m: 1.0, parcel_sigma_h_m: 0.3, status: "user-confirmed" }),
    decided(30, 0, { status: "removed" }),
    decided(40, 0, { outside_parcel_m: 1.6, parcel_sigma_h_m: 0.3, status: "removed" }),
  ];
  const by = (show: boolean) => treesToDraw(trees, show).map(t => `${t.tree.x}${t.demoted ? "d" : ""}`);
  assert.deepEqual(by(false), ["0", "20"]);
  assert.deepEqual(by(true), ["0", "10d", "20"]);
});

test("neighbour trees are not drawn by default and a note says how many and where they are listed", () => {
  const trees = [decided(20, 20, {}), decided(60, 20, { outside_parcel_m: 1.3, parcel_sigma_h_m: 0.3 }), decided(80, 20, { outside_parcel_m: 1.6, parcel_sigma_h_m: 0.3 })];
  const m = buildMassing(section({ trees }), footprints, flat, fmt);
  assert.equal((m.trees.children[0] as THREE.InstancedMesh).count, 1);
  assert.deepEqual(m.notes, ["2 tree candidates have their centre outside the parcel and are hidden. They are listed in the panel."]);
  const shown = buildMassing(section({ trees }), footprints, flat, fmt, { showOutsideTrees: true });
  const [crowns, , faint] = shown.trees.children as THREE.InstancedMesh[];
  assert.equal(crowns.count, 1);
  assert.equal(faint.count, 2); // demoted: their own instanced mesh, no labels
  assert.equal(shown.labels.filter(l => l.layer === "trees").length, 1);
  assert.deepEqual(shown.notes, []);
});

test("label declutter keeps the tallest of any group closer than the separation, then the next far one", () => {
  const items = [{ x: 0, y: 0, height_m: 5 }, { x: 1, y: 0, height_m: 8 }, { x: 10, y: 0, height_m: 3 }, { x: 11.5, y: 0, height_m: 4 }];
  const { kept, hidden } = declutterLabels(items, 4);
  assert.deepEqual(kept.map(i => i.height_m), [8, 4]);
  assert.equal(hidden, 2);
  assert.deepEqual(declutterLabels([], 4), { kept: [], hidden: 0 });
});

test("three crowded candidates get one label and a note; they are all still drawn", () => {
  const trees = [tree(20, 20), tree(21, 20), tree(21.5, 20.5)];
  const m = buildMassing(section({ trees }), footprints, flat, fmt);
  assert.equal((m.trees.children[0] as THREE.InstancedMesh).count, 3);
  assert.equal(m.labels.filter(l => l.layer === "trees").length, 1);
  assert.deepEqual(m.notes, ["2 tree labels are hidden because they would overlap. Every tree is listed in the panel."]);
});

test("a confirmed tree's label says you confirmed it and keeps the height as an estimate", () => {
  const m = buildMassing(section({ trees: [decided(20, 20, { status: "user-confirmed", decided: "2026-12-01", prov: "structures.tree_confirmed" })] }), footprints, flat, fmt);
  assert.equal(m.labels.find(l => l.layer === "trees")!.text,
    "Tree, confirmed by you 2026-12-01 · height estimated 5.0 ± 0.9 m · crown size not measured · 2020-10-08");
  assert.equal(m.labels.find(l => l.layer === "trees")!.tone, "confirmed");
});

test("with no fences the Fences toggle is disabled and says to draw one; with a fence it is live", () => {
  assert.deepEqual(fenceLayerState(section()), { disabled: true, message: "No fences found. Draw one to add it." });
  assert.deepEqual(fenceLayerState(section({ fences: [fence()] })), { disabled: false, message: null });
  assert.deepEqual(fenceLayerState(undefined), { disabled: false, message: null });
});

test("fences you designed are counted: none found in the data, but 2 in Design, says so", () => {
  assert.deepEqual(fenceLayerState(section(), 2), { disabled: true,
    message: "No fences found in the data. 2 fences you designed are in Design." });
  assert.deepEqual(fenceLayerState(section(), 1), { disabled: true,
    message: "No fences found in the data. 1 fence you designed is in Design." });
  assert.deepEqual(fenceLayerState(section({ fences: [fence()] }), 3), { disabled: false, message: null });
});

test("a tree is a probable neighbour's only beyond 2 sigma of the parcel line; near it, it is drawn", () => {
  const near = decided(10, 0, { outside_parcel_m: 1.3, parcel_sigma_h_m: 2 }); // 2 sigma is 4 m
  const far = decided(20, 0, { outside_parcel_m: 4.1, parcel_sigma_h_m: 2 });
  const unsure = decided(30, 0, { outside_parcel_m: 9, parcel_sigma_h_m: null });
  assert.equal(isNeighbourTree(near), false);
  assert.equal(isNeighbourTree(far), true);
  assert.equal(isNeighbourTree(unsure), false); // no uncertainty recorded: no claim
  assert.deepEqual(treesToDraw([near, far, unsure], false).map(t => t.tree.x), [10, 30]);
  assert.equal(treeNote(near), "Centre 1.3 m outside the parcel line, within its uncertainty (2 sigma 4.0 m): near the line.");
  assert.equal(treeNote(far), "Centre 4.1 m outside the parcel: probably a neighbour's tree.");
  assert.equal(treeNote(unsure), "Centre 9.0 m outside the parcel; the parcel line's uncertainty is not recorded.");
  assert.equal(treeNote(decided(0, 0, {})), null);
});

test("the ground sigma shown for an object is the one in the checks, and says when there are none", () => {
  assert.equal(groundSigmaText("current", 0.0312), "Ground sigma 0.03 m (from the checks).");
  assert.equal(groundSigmaText("current", null), "Ground sigma: unknown.");
  assert.equal(groundSigmaText("stale", 0.03), "Ground sigma: not checked yet.");
  assert.equal(groundSigmaText("missing", undefined), "Ground sigma: not checked yet.");
});
