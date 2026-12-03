// Run with: node --test tests/objects3d.test.ts (see massing.test.ts). No new dependency.
import * as THREE from "three";
import test from "node:test";
import assert from "node:assert/strict";
import {
  buildObjects, markSelected, headingToward, objectCentre, pergolaPosts, fencePosts, plantGrid, rotateHandle,
  rotatePointsAbout, toLocalObjects, translatePoints, halfLength, ROTATE_HANDLE_OFFSET_M,
} from "../src/studio/objects3d.ts";
import type { DraftObject, ObjectParam } from "../src/studio/types.ts";
import type { Point } from "../src/pack.ts";

const ORIGIN = { e: 705000, n: 5659000 };
const flat = (): number => 0;
const def = (value: number | boolean | string): ObjectParam => ({ value, source: "default" });
const prov = { source: "studio", method: "m", acquired: "2026-12-01", status: "designed" as const, sigma_v_m: 0.1 };

/** The engine's rectangle: centre (cx, cy), long side `length` along `heading` degrees from north. */
function rect(cx: number, cy: number, length: number, width: number, heading: number): Point[] {
  const h = heading * Math.PI / 180, a = [Math.sin(h), Math.cos(h)], b = [Math.cos(h), -Math.sin(h)];
  const ring = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([sl, ss]): Point =>
    [cx + sl * length / 2 * a[0] + ss * width / 2 * b[0], cy + sl * length / 2 * a[1] + ss * width / 2 * b[1]]);
  return [...ring, ring[0]];
}
const poly = (id: string, kind: DraftObject["kind"], ring: Point[], heading: number, params: Record<string, ObjectParam>): DraftObject => ({
  id, kind, option: "A", geometry_projected: { type: "Polygon", coordinates: [ring.map(([x, y]): Point => [x + ORIGIN.e, y + ORIGIN.n])] },
  heading_deg: heading, params, status: "designed", provenance: prov,
});
const line = (id: string, a: Point, b: Point, height = 1.8): DraftObject => ({
  id, kind: "fence", option: "A",
  geometry_projected: { type: "LineString", coordinates: [[a[0] + ORIGIN.e, a[1] + ORIGIN.n], [b[0] + ORIGIN.e, b[1] + ORIGIN.n]] },
  heading_deg: headingToward(a, b), params: { height_m: def(height) }, status: "designed", provenance: prov,
});
const deck = (): DraftObject => poly("d", "deck", rect(10, 10, 4.8, 3.6, 0), 0,
  { length_m: def(4.8), width_m: def(3.6), top_m_above_ground: def(0.6), rail: def(true), rail_height_m: def(0.9) });
const pergola = (): DraftObject => poly("p", "pergola", rect(10, 10, 4, 3, 0), 0,
  { length_m: def(4), width_m: def(3), height_m: def(2.4), post_spacing_m: def(2) });
const bed = (): DraftObject => poly("b", "planting", rect(10, 10, 3, 1.2, 0), 0,
  { length_m: def(3), width_m: def(1.2), species_class: def("shrub"), mature_height_m: def(1) });
const pit = (): DraftObject => {
  const ring: Point[] = Array.from({ length: 32 }, (_, i): Point => [10 + 0.5 * Math.cos(i * Math.PI / 16), 10 + 0.5 * Math.sin(i * Math.PI / 16)]);
  return poly("pit", "fire_pit", [...ring, ring[0]], 0, { diameter_m: def(1) });
};

test("drafts become local objects: origin removed, ring opened, only this option", () => {
  const other = { ...deck(), id: "x", option: "B" as const };
  const [d] = toLocalObjects([deck(), other], ORIGIN, "A");
  assert.equal(d.id, "d");
  assert.equal(d.ring!.length, 4);
  assert.deepEqual(objectCentre(d).map(v => Math.round(v * 1e6) / 1e6), [10, 10]);
  assert.equal(toLocalObjects([deck()], ORIGIN, null).length, 0);
});

test("a fence is a line whose centre is its midpoint and whose half length is half its length", () => {
  const [f] = toLocalObjects([line("f", [0, 0], [3, 4])], ORIGIN, "A");
  assert.deepEqual(objectCentre(f), [1.5, 2]);
  assert.equal(halfLength(f), 2.5);
});

test("the rotate handle sits beyond the long end, along the heading", () => {
  const [d] = toLocalObjects([deck()], ORIGIN, "A");
  const [hx, hy] = rotateHandle(d);
  assert.ok(Math.abs(hx - 10) < 1e-9);
  assert.ok(Math.abs(hy - (10 + 2.4 + ROTATE_HANDLE_OFFSET_M)) < 1e-9);
  const [east] = toLocalObjects([poly("e", "deck", rect(10, 10, 4.8, 3.6, 90), 90, deck().params)], ORIGIN, "A");
  const [ex, ey] = rotateHandle(east);
  assert.ok(Math.abs(ex - (10 + 2.4 + ROTATE_HANDLE_OFFSET_M)) < 1e-9 && Math.abs(ey - 10) < 1e-9);
});

test("heading toward a point is clockwise degrees from north", () => {
  assert.equal(headingToward([0, 0], [0, 5]), 0);
  assert.equal(headingToward([0, 0], [5, 0]), 90);
  assert.equal(headingToward([0, 0], [0, -5]), 180);
  assert.equal(headingToward([0, 0], [-5, 0]), 270);
});

test("translating and turning points about a centre, clockwise", () => {
  assert.deepEqual(translatePoints([[1, 2], [3, 4]], 10, -1), [[11, 1], [13, 3]]);
  const [x, y] = rotatePointsAbout([[0, 1]], [0, 0], 90)[0]; // north turned 90 degrees clockwise is east
  assert.ok(Math.abs(x - 1) < 1e-12 && Math.abs(y) < 1e-12);
});

test("pergola: a post every 2 m along each 4 m side makes 6 posts", () => {
  const [p] = toLocalObjects([pergola()], ORIGIN, "A");
  const posts = pergolaPosts(p, 2);
  assert.equal(posts.length, 6);
  assert.deepEqual(posts.map(q => Math.round(q[1] * 1e6) / 1e6).sort((a, b) => a - b), [8, 8, 10, 10, 12, 12]);
});

test("fence posts: 5 m at 2.4 m spacing is 3 spans, so 4 posts, ends included", () => {
  const [f] = toLocalObjects([line("f", [0, 0], [3, 4])], ORIGIN, "A");
  const posts = fencePosts(f, 2.4);
  assert.equal(posts.length, 4);
  assert.deepEqual(posts[0], [0, 0]);
  assert.ok(Math.abs(posts[3][0] - 3) < 1e-12 && Math.abs(posts[3][1] - 4) < 1e-12);
});

test("a 3 x 1.2 m bed at 0.9 m spacing holds 3 plants in a row along its long side", () => {
  const [b] = toLocalObjects([bed()], ORIGIN, "A");
  const plants = plantGrid(b, 0.9).map(q => q.map(v => Math.round(v * 1e6) / 1e6));
  assert.deepEqual(plants, [[10, 9], [10, 10], [10, 11]]);
});

test("placed objects are opaque and solid, never the hatched translucent look of inferred items", () => {
  const objs = toLocalObjects([deck(), pergola(), bed(), pit(), line("g", [0, 0], [3, 4])], ORIGIN, "A");
  const built = buildObjects(objs, flat, { selected: null, floors: {} });
  built.group.traverse(o => {
    if (o instanceof THREE.Mesh) for (const m of ([] as THREE.Material[]).concat(o.material)) assert.equal(m.transparent, false);
  });
  assert.equal(built.group.children.length, 5);
  assert.deepEqual(built.group.children.map(c => c.userData.objectId), ["d", "p", "b", "pit", "g"]);
});

test("instancing: the pergola's 6 posts are one instanced mesh; the bed's plants too", () => {
  const objs = toLocalObjects([pergola(), bed()], ORIGIN, "A");
  const built = buildObjects(objs, flat, { selected: null, floors: {} });
  const instanced = (g: THREE.Object3D): THREE.InstancedMesh[] => g.children.filter((c): c is THREE.InstancedMesh => c instanceof THREE.InstancedMesh);
  const posts = instanced(built.group.children[0]).find(m => m.name === "posts")!;
  assert.equal(posts.count, 6);
  assert.equal(instanced(built.group.children[1]).find(m => m.name === "plants")!.count, 3);
});

test("the deck floor comes from the engine when it is known, else from the ground and the default top", () => {
  const objs = toLocalObjects([deck()], ORIGIN, "A");
  const top = (g: THREE.Group): number => {
    const slab = g.children[0].children.find(c => c.name === "floor") as THREE.Mesh;
    slab.geometry.computeBoundingBox();
    return slab.geometry.boundingBox!.max.y;
  };
  assert.equal(top(buildObjects(objs, flat, { selected: null, floors: { d: 3.25 } }).group), 3.25);
  assert.equal(top(buildObjects(objs, flat, { selected: null, floors: {} }).group), Math.fround(0.6));
});

test("each object has a label saying it is designed, and a selected one has a rotate handle", () => {
  const objs = toLocalObjects([deck()], ORIGIN, "A");
  const plain = buildObjects(objs, flat, { selected: null, floors: {} });
  assert.equal(plain.labels.length, 1);
  assert.equal(plain.labels[0].tone, "designed");
  assert.match(plain.labels[0].text, /^Deck · designed by you/);
  assert.equal(plain.handles.length, 0);
  const picked = buildObjects(objs, flat, { selected: "d", floors: {} });
  assert.equal(picked.handles.length, 1);
  assert.equal(picked.handles[0].userData.handleFor, "d");
});

test("markSelected puts the selected object's meshes (not its handle) on the layer, and nothing else", () => {
  const { group } = buildObjects(toLocalObjects([deck(), pergola()], ORIGIN, "A"), flat, { selected: "d", floors: {} });
  const meshes = (g: THREE.Object3D): THREE.Mesh[] => { const out: THREE.Mesh[] = []; g.traverse(o => { if (o instanceof THREE.Mesh) out.push(o); }); return out; };
  const deckGroup = group.children.find(c => c.userData.objectId === "d")!;
  const pergolaGroup = group.children.find(c => c.userData.objectId === "p")!;
  const handles = meshes(deckGroup).filter(m => m.userData.handleFor);
  assert.equal(handles.length, 1);
  const count = markSelected(group, "d", 1);
  assert.equal(count, meshes(deckGroup).length - 1);
  for (const m of meshes(deckGroup)) assert.equal(m.layers.isEnabled(1), !m.userData.handleFor);
  for (const m of meshes(pergolaGroup)) assert.equal(m.layers.isEnabled(1), false);
  assert.equal(markSelected(group, "d", 1), count); // idempotent
  assert.equal(markSelected(group, null, 1), 0);
});
