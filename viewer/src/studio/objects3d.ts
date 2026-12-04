// Placed design objects for the 3D view (ADR 0023, homeowner P2): deck, pergola, fire pit, planting
// and fence, drawn in code with no GLTF and no images. Local metres relative to the pack origin,
// three.js axes (x east, y up, z = -north), like massing.ts.
//
// Placed objects look unlike inferred items on purpose: inferred house and trees are translucent and
// hatched; placed objects are opaque and solid, with a dark outline, and their label says they are
// designed by you. Every number shown about an object comes from the engine's checks; the sizes drawn
// here are the object's own footprint and params from the draft.
//
// Pure helpers (centre, handle, heading, posts, plant grid) have no three.js in them so they can be
// tested under plain node (viewer/tests/objects3d.test.ts).
import * as THREE from "three";
import type { Point } from "../pack.ts";
import { counterClockwise, fenceGeometry, type Ground, type MassingLabel } from "../yard/scene/massing.ts";
import { buildDeck, deckLayout } from "../yard/scene/builders/deck.ts";
import type { DraftObject, ObjectKind, ObjectParam, Slot } from "./types.ts";

export interface LocalObject {
  id: string;
  kind: ObjectKind;
  heading_deg: number;
  /** Open counter-clockwise ring for a polygon kind; null for a fence. */
  ring: Point[] | null;
  /** The polyline of a fence; null for a polygon kind. */
  line: Point[] | null;
  params: Record<string, ObjectParam>;
}

/** The rotate handle sits this far beyond the object's long end (m). A drawing size, not a rule. */
export const ROTATE_HANDLE_OFFSET_M = 0.7;
/** Drawing sizes (m): none is a measurement or a rule. */
export const POST_RADIUS_M = 0.07;
export const RAIL_POST_SPACING_M = 1.2;
export const FENCE_POST_SPACING_M = 2.4;
export const PLANT_SPACING_M = 0.9;
export const RAFTER_SPACING_M = 0.5;
export const PIT_WALL_HEIGHT_M = 0.35;
/** Turn by this many degrees with the Turn buttons (the handle is the main way to turn). */
export const ROTATE_STEP_DEG = 15;

export const OBJECT_LIBRARY: { kind: ObjectKind; label: string; hint: string }[] = [
  { kind: "deck", label: "Deck", hint: "A raised platform. Click the yard to place it." },
  { kind: "pergola", label: "Pergola", hint: "Posts and rafters. Click the yard to place it." },
  { kind: "fire_pit", label: "Fire pit", hint: "A ring on the ground. Click the yard to place it." },
  { kind: "planting", label: "Planting", hint: "A planting bed. Click the yard to place it." },
  { kind: "fence", label: "Fence", hint: "Press where it starts and drag to where it ends." },
];
export const KIND_LABEL: Record<ObjectKind, string> = {
  deck: "Deck", pergola: "Pergola", fire_pit: "Fire pit", planting: "Planting", fence: "Fence",
};

const COLORS = { deck: 0xb98a5a, pergola: 0x8a6a4a, pit: 0x6b6b6b, flame: 0xe8741c, bed: 0x6a4a32, plant: 0x3f7d3a,
  fence: 0x9c7a52, selected: 0xffcc00, outline: 0x2b2b2b, handle: 0xffcc00 };

const toThree = (x: number, y: number, h: number): THREE.Vector3 => new THREE.Vector3(x, h, -y);
const dir = (headingDeg: number): Point => [Math.sin(headingDeg * Math.PI / 180), Math.cos(headingDeg * Math.PI / 180)];
const num = (o: LocalObject, name: string, fallback: number): number => {
  const v = o.params[name]?.value;
  return typeof v === "number" && Number.isFinite(v) ? v : fallback;
};

export function toLocalObjects(objects: DraftObject[], origin: { e: number; n: number }, slot: Slot | null): LocalObject[] {
  return objects.filter(o => slot != null && o.option === slot).map(o => {
    const g = o.geometry_projected;
    const local = (p: Point): Point => [p[0] - origin.e, p[1] - origin.n];
    return g.type === "LineString"
      ? { id: o.id, kind: o.kind, heading_deg: o.heading_deg, ring: null, line: g.coordinates.map(local), params: o.params }
      : { id: o.id, kind: o.kind, heading_deg: o.heading_deg, ring: counterClockwise(g.coordinates[0].map(local)), line: null, params: o.params };
  });
}

export function objectCentre(o: LocalObject): Point {
  if (o.line) {
    const a = o.line[0], b = o.line[o.line.length - 1];
    return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  }
  const r = o.ring!;
  return [r.reduce((s, p) => s + p[0], 0) / r.length, r.reduce((s, p) => s + p[1], 0) / r.length];
}

/** Half the extent along the heading: half a fence's length, a polygon's farthest vertex along it. */
export function halfLength(o: LocalObject): number {
  const c = objectCentre(o);
  if (o.line) return Math.hypot(o.line[o.line.length - 1][0] - o.line[0][0], o.line[o.line.length - 1][1] - o.line[0][1]) / 2;
  const d = dir(o.heading_deg);
  return Math.max(...o.ring!.map(p => Math.abs((p[0] - c[0]) * d[0] + (p[1] - c[1]) * d[1])));
}

export function rotateHandle(o: LocalObject): Point {
  const c = objectCentre(o), d = dir(o.heading_deg), r = halfLength(o) + ROTATE_HANDLE_OFFSET_M;
  return [c[0] + d[0] * r, c[1] + d[1] * r];
}

/** Degrees clockwise from north, in [0, 360), of the direction from one point to another. */
export function headingToward(from: Point, to: Point): number {
  const deg = Math.atan2(to[0] - from[0], to[1] - from[1]) * 180 / Math.PI;
  return ((deg % 360) + 360) % 360;
}

export const translatePoints = (points: Point[], dx: number, dy: number): Point[] => points.map(([x, y]) => [x + dx, y + dy]);

/** Turn points about a centre by `deltaDeg` clockwise seen from above, north up. */
export function rotatePointsAbout(points: Point[], centre: Point, deltaDeg: number): Point[] {
  const a = deltaDeg * Math.PI / 180, c = Math.cos(a), s = Math.sin(a);
  return points.map(([x, y]) => {
    const dx = x - centre[0], dy = y - centre[1];
    return [centre[0] + dx * c + dy * s, centre[1] - dx * s + dy * c];
  });
}

function spans(a: Point, b: Point, spacing: number): Point[] {
  const n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / spacing));
  return Array.from({ length: n + 1 }, (_, i): Point => [a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n]);
}

/** The two long sides of a rectangular ring, each as [start, end] in the same direction. */
function longSides(ring: Point[]): [[Point, Point], [Point, Point]] {
  const [p0, p1, p2, p3] = ring;
  return Math.hypot(p1[0] - p0[0], p1[1] - p0[1]) >= Math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    ? [[p0, p1], [p3, p2]] : [[p1, p2], [p0, p3]];
}

export function pergolaPosts(o: LocalObject, spacing: number): Point[] {
  return longSides(o.ring!).flatMap(([a, b]) => spans(a, b, spacing));
}

export function fencePosts(o: LocalObject, spacing: number): Point[] {
  return o.line!.slice(1).flatMap((b, i) => (i ? spans(o.line![i], b, spacing).slice(1) : spans(o.line![0], b, spacing)));
}

/** Plants in a row-and-column grid at about `spacing` in the bed's own frame (long side along the heading). */
export function plantGrid(o: LocalObject, spacing: number): Point[] {
  const [a, b] = longSides(o.ring!)[0], [c, d] = longSides(o.ring!)[1];
  const length = Math.hypot(b[0] - a[0], b[1] - a[1]), width = Math.hypot(c[0] - a[0], c[1] - a[1]);
  const cols = Math.max(1, Math.floor(length / spacing)), rows = Math.max(1, Math.floor(width / spacing));
  const out: Point[] = [];
  for (let r = 0; r < rows; r++) for (let k = 0; k < cols; k++) {
    const u = (k + 0.5) / cols, v = (r + 0.5) / rows;
    const left: Point = [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u];
    const right: Point = [c[0] + (d[0] - c[0]) * u, c[1] + (d[1] - c[1]) * u];
    out.push([left[0] + (right[0] - left[0]) * v, left[1] + (right[1] - left[1]) * v]);
  }
  return out;
}

const solid = (color: number): THREE.MeshLambertMaterial => new THREE.MeshLambertMaterial({ color });

function meanGround(points: Point[], ground: Ground): number {
  const g = points.map(([x, y]) => ground(x, y)).filter(Number.isFinite);
  return g.length ? g.reduce((s, v) => s + v, 0) / g.length : 0;
}

function instances(name: string, geometry: THREE.BufferGeometry, color: number,
  items: { at: THREE.Vector3; scale: THREE.Vector3; turn?: number }[]): THREE.InstancedMesh {
  const mesh = new THREE.InstancedMesh(geometry, solid(color), items.length);
  mesh.name = name;
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0);
  items.forEach((item, i) => mesh.setMatrixAt(i, m.compose(item.at, q.setFromAxisAngle(up, item.turn ?? 0), item.scale)));
  mesh.instanceMatrix.needsUpdate = true;
  return mesh;
}

const outline = (geometry: THREE.BufferGeometry): THREE.LineSegments =>
  new THREE.LineSegments(new THREE.EdgesGeometry(geometry, 30), new THREE.LineBasicMaterial({ color: COLORS.outline }));

function ringLoop(ring: Point[], y: number, color: number): THREE.LineLoop {
  return new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(ring.map(([x, z]) => toThree(x, z, y))), new THREE.LineBasicMaterial({ color }));
}

export interface BuildOptions {
  selected: string | null;
  /** Deck floor heights from the engine's checks, relative to the pack origin, by object id. */
  floors: Record<string, number>;
}
export interface BuiltObjects { group: THREE.Group; labels: MassingLabel[]; handles: THREE.Mesh[] }

function deckGroup(o: LocalObject, ground: Ground, floors: Record<string, number>, g: THREE.Group): number {
  const ring = o.ring!;
  const input = {
    ring, headingDeg: o.heading_deg, topAboveGround: num(o, "top_m_above_ground", 0), floorLevel: floors[o.id],
    rail: o.params.rail?.value === true, railHeight: num(o, "rail_height_m", 0.9),
  };
  let layout;
  try {
    layout = deckLayout(input, ground);
  } catch {
    // The ground under the deck is not known: draw nothing for it rather than a deck at a guessed level.
    return 0;
  }
  const floor = layout.floor;
  const built = buildDeck(input, layout);
  const slab = new THREE.Mesh(built.parts.find(p => p.name === "floor")!.geometry, solid(COLORS.deck));
  const cap = new THREE.Mesh(built.parts.find(p => p.name === "top")!.geometry, solid(COLORS.deck));
  slab.name = "floor";
  g.add(slab, cap, outline(slab.geometry));
  const edge = ring.flatMap((p, i) => spans(p, ring[(i + 1) % ring.length], RAIL_POST_SPACING_M).slice(0, -1));
  g.add(instances("posts", new THREE.CylinderGeometry(1, 1, 1, 6), COLORS.pergola, built.posts));
  if (o.params.rail?.value === true) {
    const rail = num(o, "rail_height_m", 0.9);
    g.add(ringLoop(ring, floor + rail, COLORS.outline), ringLoop(ring, floor + rail / 2, COLORS.outline));
    g.add(instances("rail-posts", new THREE.CylinderGeometry(1, 1, 1, 5), COLORS.pergola, edge.map(([x, y]) =>
      ({ at: toThree(x, y, floor + rail / 2), scale: new THREE.Vector3(0.03, rail, 0.03) }))));
  }
  return floor + (o.params.rail?.value === true ? num(o, "rail_height_m", 0.9) : 0);
}

function pergolaGroup(o: LocalObject, ground: Ground, g: THREE.Group): number {
  const ring = o.ring!, c = objectCentre(o);
  const height = num(o, "height_m", 2.4), spacing = num(o, "post_spacing_m", 2);
  const top = meanGround([c], ground) + height;
  const posts = pergolaPosts(o, spacing);
  g.add(instances("posts", new THREE.CylinderGeometry(1, 1, 1, 6), COLORS.pergola, posts.map(([x, y]) => {
    const base = ground(x, y), b = Number.isFinite(base) ? base : top - height;
    return { at: toThree(x, y, b + (top - b) / 2), scale: new THREE.Vector3(POST_RADIUS_M * 1.4, top - b, POST_RADIUS_M * 1.4) };
  })));
  const [[a, b], [c2, d]] = longSides(ring);
  const length = Math.hypot(b[0] - a[0], b[1] - a[1]), width = Math.hypot(c2[0] - a[0], c2[1] - a[1]);
  const turn = Math.PI - o.heading_deg * Math.PI / 180;
  const box = new THREE.BoxGeometry(1, 1, 1);
  const beams = [[a, b], [c2, d]].map(([p, q]) => ({ at: toThree((p[0] + q[0]) / 2, (p[1] + q[1]) / 2, top),
    scale: new THREE.Vector3(0.1, 0.16, length), turn }));
  const count = Math.max(2, Math.floor(length / RAFTER_SPACING_M) + 1);
  const rafters = Array.from({ length: count }, (_, i) => {
    const t = i / (count - 1);
    const mid: Point = [(a[0] + (b[0] - a[0]) * t + c2[0] + (d[0] - c2[0]) * t) / 2, (a[1] + (b[1] - a[1]) * t + c2[1] + (d[1] - c2[1]) * t) / 2];
    return { at: toThree(mid[0], mid[1], top + 0.1), scale: new THREE.Vector3(width, 0.06, 0.07), turn };
  });
  g.add(instances("beams", box, COLORS.pergola, beams), instances("rafters", box, COLORS.pergola, rafters));
  return top + 0.1;
}

function pitGroup(o: LocalObject, ground: Ground, g: THREE.Group): number {
  const [cx, cy] = objectCentre(o);
  const r = num(o, "diameter_m", 1) / 2;
  const base = meanGround([[cx, cy]], ground);
  const wall = new THREE.Mesh(new THREE.CylinderGeometry(r, r * 1.08, PIT_WALL_HEIGHT_M, 24, 1, true), solid(COLORS.pit));
  wall.position.copy(toThree(cx, cy, base + PIT_WALL_HEIGHT_M / 2));
  const floorDisc = new THREE.Mesh(new THREE.CylinderGeometry(r * 0.92, r * 0.92, 0.02, 24), solid(0x2a2a2a));
  floorDisc.position.copy(toThree(cx, cy, base + PIT_WALL_HEIGHT_M * 0.7));
  const flame = new THREE.Mesh(new THREE.CylinderGeometry(0, r * 0.45, PIT_WALL_HEIGHT_M * 1.1, 10), new THREE.MeshBasicMaterial({ color: COLORS.flame }));
  flame.position.copy(toThree(cx, cy, base + PIT_WALL_HEIGHT_M * 1.2));
  g.add(wall, floorDisc, flame);
  return base + PIT_WALL_HEIGHT_M * 1.8;
}

function bedGroup(o: LocalObject, ground: Ground, g: THREE.Group): number {
  const ring = o.ring!;
  const lift = 0.06;
  const points = ring.map(([x, y]) => { const h = ground(x, y); return toThree(x, y, (Number.isFinite(h) ? h : 0) + lift); });
  g.add(new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color: COLORS.bed })));
  const mature = num(o, "mature_height_m", 1);
  const plants = plantGrid(o, PLANT_SPACING_M);
  g.add(instances("plants", new THREE.SphereGeometry(1, 10, 7), COLORS.plant, plants.map(([x, y]) => {
    const h = ground(x, y), base = Number.isFinite(h) ? h : 0;
    return { at: toThree(x, y, base + mature * 0.4), scale: new THREE.Vector3(mature * 0.4, mature * 0.4, mature * 0.4) };
  })));
  return meanGround([objectCentre(o)], ground) + mature;
}

function fenceObjectGroup(o: LocalObject, ground: Ground, g: THREE.Group): number {
  const height = num(o, "height_m", 1.8);
  const ribbon = fenceGeometry(o.line!, height, ground);
  g.add(new THREE.Mesh(ribbon, solid(COLORS.fence)), outline(ribbon));
  g.add(instances("posts", new THREE.CylinderGeometry(1, 1, 1, 5), COLORS.pergola, fencePosts(o, FENCE_POST_SPACING_M).map(([x, y]) => {
    const h = ground(x, y), base = Number.isFinite(h) ? h : 0;
    return { at: toThree(x, y, base + height / 2), scale: new THREE.Vector3(0.05, height + 0.1, 0.05) };
  })));
  return meanGround([objectCentre(o)], ground) + height;
}

/** Put the selected object's meshes on `layer` (the post pipeline's selection ring). Skips its handle and ring lines. Returns the count. */
export function markSelected(group: THREE.Object3D, id: string | null, layer: number): number {
  if (id === null) return 0;
  let count = 0;
  for (const child of group.children) {
    if (child.userData.objectId !== id) continue;
    child.traverse(o => {
      if (!(o instanceof THREE.Mesh) || o.userData.handleFor) return;
      o.layers.enable(layer);
      count++;
    });
  }
  return count;
}

/** Draw the objects of one option. Each object is its own group, tagged with `userData.objectId`. */
export function buildObjects(objects: LocalObject[], ground: Ground, options: BuildOptions): BuiltObjects {
  const group = new THREE.Group();
  group.name = "objects";
  const labels: MassingLabel[] = [];
  const handles: THREE.Mesh[] = [];
  for (const o of objects) {
    const g = new THREE.Group();
    g.userData.objectId = o.id;
    g.userData.objectKind = o.kind;
    g.name = o.kind;
    const top = o.kind === "deck" ? deckGroup(o, ground, options.floors, g)
      : o.kind === "pergola" ? pergolaGroup(o, ground, g)
      : o.kind === "fire_pit" ? pitGroup(o, ground, g)
      : o.kind === "planting" ? bedGroup(o, ground, g)
      : fenceObjectGroup(o, ground, g);
    const [cx, cy] = objectCentre(o);
    const picked = options.selected === o.id;
    if (picked) {
      if (o.ring) g.add(ringLoop(o.ring, meanGround([[cx, cy]], ground) + 0.08, COLORS.selected));
      const [hx, hy] = rotateHandle(o);
      const h = ground(hx, hy);
      const handle = new THREE.Mesh(new THREE.SphereGeometry(0.28, 12, 8), new THREE.MeshBasicMaterial({ color: COLORS.handle }));
      handle.position.copy(toThree(hx, hy, (Number.isFinite(h) ? h : meanGround([[cx, cy]], ground)) + 0.35));
      handle.userData.handleFor = o.id;
      handles.push(handle);
      g.add(handle);
    }
    labels.push({ layer: "objects", tone: "designed", text: `${KIND_LABEL[o.kind]} · designed by you${picked ? " · selected" : ""}`,
      anchor: toThree(cx, cy, top + 0.4) });
    group.add(g);
  }
  return { group, labels, handles };
}

/** Freehand drawing in the 3D view (ADR 0024). Points are local metres, like every other scene point. */
export interface DrawScene {
  /** True while the pen is armed: a press-drag-release stroke is captured instead of orbiting. */
  active: boolean;
  /** The stroke under review as drawn, and the engine's cleaned shape; both optional. */
  raw: Point[] | null;
  cleaned: Point[] | null;
  closed: boolean;
  /** A finished stroke: the ground hits in order, and how many samples missed the ground. */
  onStroke: (points: Point[], misses: number) => void;
}

/** What the 3D view needs to draw placed objects and to place, select, move and turn them. */
export interface ObjectScene {
  objects: LocalObject[];
  floors: Record<string, number>;
  selected: string | null;
  /** The kind being placed, or null when selecting. */
  tool: ObjectKind | null;
  onPlace: (point: Point, end: Point | null) => void;
  onSelect: (id: string | null) => void;
  onMove: (id: string, centre: Point) => void;
  onRotate: (id: string, headingDeg: number) => void;
  draw?: DrawScene;
}

/** A drag shorter than this (m) is a click: place at the point, or select. A drawing tolerance. */
export const CLICK_DRAG_M = 0.3;
