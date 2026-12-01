// House, tree and fence massing for the 3D site view (ADR 0022, homeowner P1b).
//
// Everything here is drawn in code: no GLTF, no images. Coordinates are local metres relative to
// the pack origin, in three.js axes (x east, y up, z = -north), so float32 stays precise.
// Heights come from `pack.structures` and are heights above the accepted ground; the ground comes
// from the caller (`Ground`), which keeps this module free of other app modules and testable
// under plain node (see viewer/tests/massing.test.ts). Only `three` is imported as a value.
//
// What is drawn, and what it claims:
//  - Inferred items (the surface-model estimate) are translucent and hatched, and carry a label
//    with the value, the sigma and the acquisition date. They are estimates, not survey.
//  - A height the homeowner confirmed is solid and labelled as confirmed.
//  - The roof is a schematic block: walls to the eave, then a smaller block up to the upper roof
//    height. It makes no claim about the real roof shape. Walls and roof are separate meshes: a
//    confirmed eave makes the walls solid, while the roof stays hatched (its height is estimated).
//  - When structures are `unknown`, nothing numeric is drawn: the footprint outline and the reason.
import * as THREE from "three";
import type { PackFence, PackTree, Point, Structures } from "../pack.ts";
import { eaveOf, heightText, isNeighbourTree, primaryBuilding, treeNote, type Format } from "./structures-view.ts";

export { eaveOf, heightText, isNeighbourTree, primaryBuilding, treeNote };

/** Relative ground height (m, relative to the pack origin) at a local point; NaN when unknown. */
export type Ground = (x: number, y: number) => number;
export type Tone = "inferred" | "confirmed" | "unknown" | "designed";
export type MassingLayer = "house" | "trees" | "fences";

export interface MassingLabel {
  layer: MassingLayer | "objects";
  tone: Tone;
  text: string;
  anchor: THREE.Vector3;
}

export interface Massing {
  house: THREE.Group;
  trees: THREE.Group;
  fences: THREE.Group;
  labels: MassingLabel[];
  /** Plain-language notes about what could not be drawn. */
  notes: string[];
}

/** Share of the footprint kept at the upper roof height (0.5 = half the size about the centroid). */
export const ROOF_TOP_SCALE = 0.5;
/** A roof less than this much above the eave is drawn flat. */
export const FLAT_ROOF_M = 0.05;
/** Tree crown: an ellipsoid whose top is the tree height and whose vertical radius is this share. */
export const CROWN_VERTICAL_SHARE = 0.4;
/** Trunk radius (m), drawn only so the crown does not float. Not a measurement. */
export const TRUNK_RADIUS_M = 0.15;
/** Trees labelled in the scene; the panel lists the rest. */
export const MAX_TREE_LABELS = 6;
/** Two tree labels closer than this in plan (m) would overlap on screen: only the taller is kept. */
export const LABEL_MIN_SEPARATION_M = 4;
/** Opacity of a neighbour's tree when you choose to show it: a hint, not a claim. */
const DEMOTED_OPACITY = 0.22;
/** Fence ribbon is drawn this high when a fence has no height (a line, not a surface). */
const OUTLINE_LIFT_M = 0.1;

const COLORS = { house: 0xc8b9a4, tree: 0x5d8a52, fence: 0x8b6b48, confirmed: 0xf4c430, unknown: 0x6b7a72 };

const toThree = (x: number, y: number, h: number): THREE.Vector3 => new THREE.Vector3(x, h, -y);

function openRing(ring: Point[]): Point[] {
  const last = ring[ring.length - 1], first = ring[0];
  return ring.length > 1 && last[0] === first[0] && last[1] === first[1] ? ring.slice(0, -1) : ring;
}

function signedArea(ring: Point[]): number {
  let sum = 0;
  for (let i = 0; i < ring.length; i++) {
    const [x, y] = ring[i], [nx, ny] = ring[(i + 1) % ring.length];
    sum += x * ny - nx * y;
  }
  return sum / 2;
}

function centroid(ring: Point[]): Point {
  const n = ring.length;
  return [ring.reduce((s, p) => s + p[0], 0) / n, ring.reduce((s, p) => s + p[1], 0) / n];
}

/** Counter-clockwise (seen from above, north up) ring without the repeated closing point. */
export function counterClockwise(ring: Point[]): Point[] {
  const open = openRing(ring);
  return signedArea(open) < 0 ? open.slice().reverse() : open;
}

type Quad = [THREE.Vector3, THREE.Vector3, THREE.Vector3, THREE.Vector3];

/** Non-indexed quads (4 vertices, 2 triangles each) so faces keep flat normals. */
function quadGeometry(quads: Quad[], cap?: { ring: Point[]; y: number }): THREE.BufferGeometry {
  const positions: number[] = [];
  const index: number[] = [];
  for (const quad of quads) {
    const base = positions.length / 3;
    for (const v of quad) positions.push(v.x, v.y, v.z);
    index.push(base, base + 1, base + 2, base, base + 2, base + 3);
  }
  if (cap) {
    const base = positions.length / 3;
    for (const [x, y] of cap.ring) positions.push(x, cap.y, -y);
    for (const [a, b, c] of THREE.ShapeUtils.triangulateShape(cap.ring.map(([x, y]) => new THREE.Vector2(x, y)), [])) {
      index.push(base + a, base + b, base + c);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setIndex(index);
  geometry.computeVertexNormals();
  return geometry;
}

/**
 * Walls: from each vertex's ground up to a level eave. n quads: 4n vertices, 6n indices.
 * `bottoms` is the ground height under each vertex of the open counter-clockwise ring.
 */
export function wallGeometry(ring: Point[], bottoms: number[], eaveY: number): THREE.BufferGeometry {
  const n = ring.length;
  if (n < 3 || bottoms.length !== n) throw new Error("a house needs a ring of at least 3 points and one ground height each");
  const quads: Quad[] = ring.map(([x0, y0], i) => {
    const [x1, y1] = ring[(i + 1) % n];
    return [toThree(x0, y0, bottoms[i]), toThree(x1, y1, bottoms[(i + 1) % n]), toThree(x1, y1, eaveY), toThree(x0, y0, eaveY)];
  });
  return quadGeometry(quads);
}

/**
 * A schematic roof block, no claim of roof shape: sides slope from the footprint at the eave up to
 * the footprint scaled by ROOF_TOP_SCALE about its centroid at the upper-roof height, plus an
 * ear-clipped top cap (n - 2 triangles). A roof within FLAT_ROOF_M of the eave is a flat cap at the
 * eave only: n vertices, n - 2 triangles.
 */
export function roofGeometry(ring: Point[], eaveY: number, ridgeY: number): THREE.BufferGeometry {
  const n = ring.length;
  if (n < 3) throw new Error("a roof needs a ring of at least 3 points");
  if (ridgeY - eaveY <= FLAT_ROOF_M) return quadGeometry([], { ring, y: eaveY });
  const [cx, cy] = centroid(ring);
  const top: Point[] = ring.map(([x, y]) => [cx + (x - cx) * ROOF_TOP_SCALE, cy + (y - cy) * ROOF_TOP_SCALE]);
  const quads: Quad[] = ring.map(([x0, y0], i) => {
    const [x1, y1] = ring[(i + 1) % n];
    const [tx0, ty0] = top[i], [tx1, ty1] = top[(i + 1) % n];
    return [toThree(x0, y0, eaveY), toThree(x1, y1, eaveY), toThree(tx1, ty1, ridgeY), toThree(tx0, ty0, ridgeY)];
  });
  return quadGeometry(quads, { ring: top, y: ridgeY });
}

/**
 * A fence as a vertical ribbon along its polyline: two vertices (ground, ground + height) per point
 * and two triangles per segment. `ground` is sampled at each point; a point without ground is dropped.
 */
export function fenceGeometry(coords: Point[], height: number, ground: Ground): THREE.BufferGeometry {
  const positions: number[] = [];
  for (const [x, y] of coords) {
    const g = ground(x, y);
    if (!Number.isFinite(g)) continue;
    positions.push(x, g, -y, x, g + height, -y);
  }
  const points = positions.length / 6;
  const index: number[] = [];
  for (let i = 0; i + 1 < points; i++) {
    const a = 2 * i;
    index.push(a, a + 2, a + 1, a + 1, a + 2, a + 3);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setIndex(index);
  geometry.computeVertexNormals();
  return geometry;
}

/** Translucent, with diagonal stripes cut out in world space, so it cannot be read as measured. */
export function inferredMaterial(color: number, opacity = 0.6): THREE.MeshLambertMaterial {
  const material = new THREE.MeshLambertMaterial({
    color, transparent: true, opacity, side: THREE.DoubleSide, depthWrite: false,
  });
  material.onBeforeCompile = shader => {
    shader.vertexShader = shader.vertexShader
      .replace("void main() {", "varying vec3 vHatch;\nvoid main() {")
      .replace("#include <begin_vertex>", `#include <begin_vertex>
        vec4 hatchPosition = vec4(transformed, 1.0);
        #ifdef USE_INSTANCING
          hatchPosition = instanceMatrix * hatchPosition;
        #endif
        vHatch = (modelMatrix * hatchPosition).xyz;`);
    shader.fragmentShader = shader.fragmentShader
      .replace("void main() {", "varying vec3 vHatch;\nvoid main() {")
      .replace("#include <clipping_planes_fragment>", `#include <clipping_planes_fragment>
        if (fract((vHatch.x + vHatch.y + vHatch.z) * 1.6) > 0.62) discard;`);
  };
  material.customProgramCacheKey = () => "slopepack-hatch";
  return material;
}

const solidMaterial = (color: number): THREE.MeshLambertMaterial =>
  new THREE.MeshLambertMaterial({ color, side: THREE.DoubleSide });

function outline(geometry: THREE.BufferGeometry, color: number): THREE.LineSegments {
  return new THREE.LineSegments(new THREE.EdgesGeometry(geometry, 30), new THREE.LineBasicMaterial({ color }));
}

function ringLine(ring: Point[], ground: Ground, color: number): THREE.LineLoop | null {
  const points: THREE.Vector3[] = [];
  for (const [x, y] of ring) {
    const g = ground(x, y);
    if (Number.isFinite(g)) points.push(toThree(x, y, g + OUTLINE_LIFT_M));
  }
  return points.length >= 3
    ? new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color }))
    : null;
}

/** The outer rings of a footprint's polygons, counter-clockwise and open. */
export function footprintRings(polygons: Point[][][]): Point[][] {
  return polygons.map(polygon => counterClockwise(polygon[0] ?? [])).filter(ring => ring.length >= 3);
}

function houseGroup(
  structures: Structures, footprints: { polygons: Point[][][] }[], ground: Ground, format: Format,
  labels: MassingLabel[], notes: string[],
): THREE.Group {
  const group = new THREE.Group();
  group.name = "house";
  if (structures.status === "unknown") {
    footprints.forEach(footprint => {
      for (const ring of footprintRings(footprint.polygons)) {
        const line = ringLine(ring, ground, COLORS.unknown);
        if (line) group.add(line);
      }
    });
    const first = footprintRings(footprints[0]?.polygons ?? [])[0];
    if (first) {
      const [cx, cy] = centroid(first);
      const g = ground(cx, cy);
      labels.push({ layer: "house", tone: "unknown", text: `House height unknown: ${structures.reason ?? "no reason recorded"}`,
        anchor: toThree(cx, cy, Number.isFinite(g) ? g : 0) });
    }
    return group;
  }
  for (const building of structures.buildings) {
    const footprint = footprints[building.footprint];
    const rings = footprintRings(footprint?.polygons ?? []);
    const eave = eaveOf(building);
    if (!footprint || !rings.length) {
      notes.push(`Building ${building.footprint + 1}: no footprint to draw.`);
      continue;
    }
    if (!eave || building.upper_roof_m == null) {
      for (const ring of rings) {
        const line = ringLine(ring, ground, COLORS.unknown);
        if (line) group.add(line);
      }
      notes.push(`Building ${building.footprint + 1}: ${building.reason ?? "no height estimate"}.`);
      continue;
    }
    for (const ring of rings) {
      const bottoms = ring.map(([x, y]) => ground(x, y));
      const known = bottoms.filter(Number.isFinite);
      if (!known.length) { notes.push(`Building ${building.footprint + 1}: no ground under it.`); continue; }
      const reference = known.reduce((s, v) => s + v, 0) / known.length;
      const eaveY = reference + eave.value;
      const ridgeY = Math.max(eaveY, reference + building.upper_roof_m);
      const walls = wallGeometry(ring, bottoms.map(v => (Number.isFinite(v) ? v : reference)), eaveY);
      const roof = roofGeometry(ring, eaveY, ridgeY);
      // Only the walls take the confirmed eave; the roof's height is still the surface-model estimate.
      group.add(
        new THREE.Mesh(walls, eave.confirmed ? solidMaterial(COLORS.confirmed) : inferredMaterial(COLORS.house)),
        outline(walls, eave.confirmed ? 0x7a5e00 : 0x4a4338),
        new THREE.Mesh(roof, inferredMaterial(COLORS.house)), outline(roof, 0x4a4338));
      const [cx, cy] = centroid(ring);
      const ridge = heightText(building.upper_roof_m, building.sigma_v_m, format);
      const lower = heightText(eave.value, eave.sigma, format);
      labels.push({
        layer: "house",
        tone: eave.confirmed ? "confirmed" : "inferred",
        text: eave.confirmed
          ? `House, roof shape schematic · eave ${lower}, confirmed by you ${building.eave?.confirmed} · upper roof ${ridge}, estimated ${structures.acquired}`
          : `House, roof shape schematic, estimated · lower roof ${lower} · upper roof ${ridge} · surface model ${structures.acquired}`,
        anchor: toThree(cx, cy, ridgeY + 0.3),
      });
    }
  }
  return group;
}

export interface DrawnTree { tree: PackTree; demoted: boolean }

/**
 * The candidates to draw. A removed one never is. One whose centre is off the parcel (a
 * neighbour's tree) is hidden unless `showOutside` is set or you confirmed it; shown unconfirmed
 * it is demoted: faint and without a label.
 */
export function treesToDraw(trees: PackTree[], showOutside: boolean): DrawnTree[] {
  const out: DrawnTree[] = [];
  for (const tree of trees) {
    if (tree.status === "removed") continue;
    const neighbour = isNeighbourTree(tree) && tree.status !== "user-confirmed";
    if (neighbour && !showOutside) continue;
    out.push({ tree, demoted: neighbour });
  }
  return out;
}

/** Keep the tallest first, then each next one only if it is at least `minSeparation` from all kept. */
export function declutterLabels<T extends { x: number; y: number; height_m: number }>(
  items: T[], minSeparation: number,
): { kept: T[]; hidden: number } {
  const kept: T[] = [];
  for (const item of items.map((value, index) => ({ value, index })).sort((a, b) => b.value.height_m - a.value.height_m || a.index - b.index)) {
    if (kept.every(k => Math.hypot(k.x - item.value.x, k.y - item.value.y) >= minSeparation)) kept.push(item.value);
  }
  return { kept, hidden: items.length - kept.length };
}

function treeGroup(trees: PackTree[], acquired: string, ground: Ground, format: Format,
  labels: MassingLabel[], notes: string[], showOutside: boolean): THREE.Group {
  const group = new THREE.Group();
  group.name = "trees";
  const hiddenNeighbours = trees.filter(t => t.status !== "removed" && isNeighbourTree(t) && t.status !== "user-confirmed").length;
  if (!showOutside && hiddenNeighbours) {
    notes.push(`${hiddenNeighbours} tree candidate${hiddenNeighbours === 1 ? " has its centre" : "s have their centre"} outside the parcel and ${hiddenNeighbours === 1 ? "is" : "are"} hidden. They are listed in the panel.`);
  }
  const placed: { tree: PackTree; ground: number; demoted: boolean }[] = [];
  let offTerrain = 0;
  for (const { tree, demoted } of treesToDraw(trees, showOutside)) {
    const g = ground(tree.x, tree.y);
    if (Number.isFinite(g)) placed.push({ tree, ground: g, demoted });
    else offTerrain++;
  }
  if (offTerrain) notes.push(`${offTerrain} tree candidate(s) lie outside the terrain and are not drawn.`);
  if (!placed.length) return group;
  const solid = placed.filter(p => !p.demoted), faint = placed.filter(p => p.demoted);
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), p = new THREE.Vector3(), s = new THREE.Vector3();
  const instances = (list: typeof placed, crownMaterial: THREE.Material): THREE.InstancedMesh[] => {
    const crowns = new THREE.InstancedMesh(new THREE.SphereGeometry(1, 14, 9), crownMaterial, list.length);
    const trunks = new THREE.InstancedMesh(new THREE.CylinderGeometry(1, 1, 1, 6), solidMaterial(0x6d5a43), list.length);
    list.forEach(({ tree, ground: g }, i) => {
      const vertical = Math.max(0.1, CROWN_VERTICAL_SHARE * tree.height_m);
      const horizontal = Math.max(0.3, tree.crown_radius_m);
      const trunk = Math.max(0.1, tree.height_m - vertical); // from the ground to the crown's centre
      crowns.setMatrixAt(i, m.compose(p.set(tree.x, g + tree.height_m - vertical, -tree.y), q, s.set(horizontal, vertical, horizontal)));
      trunks.setMatrixAt(i, m.compose(p.set(tree.x, g + trunk / 2, -tree.y), q, s.set(TRUNK_RADIUS_M, trunk, TRUNK_RADIUS_M)));
    });
    crowns.instanceMatrix.needsUpdate = trunks.instanceMatrix.needsUpdate = true;
    return [crowns, trunks];
  };
  if (solid.length) group.add(...instances(solid, inferredMaterial(COLORS.tree)));
  else group.add(new THREE.Group()); // keeps [crowns, trunks, faint] positions stable for callers
  if (faint.length) group.add(...instances(faint, inferredMaterial(COLORS.tree, DEMOTED_OPACITY)).slice(0, 1));
  // Labels: confirmed trees first (you looked at them), then the tallest; never two within the separation.
  const labelled = declutterLabels(solid.map(({ tree, ground: g }) => ({ x: tree.x, y: tree.y, height_m: tree.height_m, tree, g })), LABEL_MIN_SEPARATION_M);
  const shown = labelled.kept.slice(0, MAX_TREE_LABELS);
  for (const { tree, g } of shown) {
    const yours = tree.status === "user-confirmed";
    const height = heightText(tree.height_m, tree.sigma_v_m, format);
    labels.push({
      layer: "trees", tone: yours ? "confirmed" : "inferred",
      text: yours
        ? `Tree, confirmed by you ${tree.decided ?? ""} · height estimated ${height} · crown size not measured · ${acquired}`
        : `Tree candidate, estimated · ${height} · crown size not measured · ${acquired}`,
      anchor: toThree(tree.x, tree.y, g + tree.height_m + 0.3),
    });
  }
  if (labelled.hidden) notes.push(`${labelled.hidden} tree label${labelled.hidden === 1 ? " is" : "s are"} hidden because they would overlap. Every tree is listed in the panel.`);
  const capped = labelled.kept.length - shown.length;
  if (capped > 0) notes.push(`${capped} more tree candidates are drawn without a label.`);
  return group;
}

function fenceGroup(fences: PackFence[], ground: Ground, format: Format, labels: MassingLabel[]): THREE.Group {
  const group = new THREE.Group();
  group.name = "fences";
  for (const fence of fences) {
    const yours = fence.status === "user-confirmed";
    const color = yours ? COLORS.confirmed : COLORS.fence;
    const tone: Tone = yours ? "confirmed" : fence.status === "designed" ? "designed" : "inferred";
    let anchor: THREE.Vector3 | null = null;
    if (fence.height_m != null && fence.height_m > 0) {
      const geometry = fenceGeometry(fence.coords, fence.height_m, ground);
      group.add(new THREE.Mesh(geometry, yours ? solidMaterial(color) : inferredMaterial(color)), outline(geometry, color));
      const top = geometry.getAttribute("position");
      if (top.count >= 2) anchor = new THREE.Vector3(top.getX(1), top.getY(1) + 0.3, top.getZ(1));
    } else {
      const points = fence.coords.flatMap(([x, y]) => {
        const g = ground(x, y);
        return Number.isFinite(g) ? [toThree(x, y, g + OUTLINE_LIFT_M)] : [];
      });
      if (points.length >= 2) {
        group.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color })));
        anchor = points[0].clone();
      }
    }
    if (anchor) {
      labels.push({
        layer: "fences", tone,
        text: fence.height_m != null && fence.height_m > 0
          ? `Fence, ${fence.status}${fence.dated ? ` ${fence.dated}` : ""} · height ${fence.sigma_v_m != null
            ? heightText(fence.height_m, fence.sigma_v_m, format) : `${fence.height_m.toFixed(1)} m (uncertainty not recorded)`}`
          : `Fence, ${fence.status} · height unknown`,
        anchor,
      });
    }
  }
  return group;
}

/** Build the three groups for a pack's structures section. Handles empty trees and fences. */
export function buildMassing(
  structures: Structures, footprints: { polygons: Point[][][] }[], ground: Ground, format: Format,
  options: { showOutsideTrees?: boolean } = {},
): Massing {
  const labels: MassingLabel[] = [];
  const notes: string[] = [];
  const unknown = structures.status === "unknown";
  return {
    house: houseGroup(structures, footprints, ground, format, labels, notes),
    trees: unknown ? new THREE.Group() : treeGroup(structures.trees, structures.acquired, ground, format, labels, notes, options.showOutsideTrees ?? false),
    fences: unknown ? new THREE.Group() : fenceGroup(structures.fences, ground, format, labels),
    labels,
    notes,
  };
}
