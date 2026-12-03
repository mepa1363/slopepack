// The cut-open diorama's two faces as meshes (UI guide §3.3, M2-11c). Geometry comes from
// scene/section.ts (true heights, plain data); this file gives it a look through the MaterialRegistry.
// `look` draws the storybook faces; `id` draws flat identification colours (the ID pass the tests count).
import * as THREE from "three";
import { MeshBasicNodeMaterial } from "three/webgpu";
import { dot, fract, positionWorld, select, uniform, vec3 } from "three/tsl";
import { cutBetween, toWorldXYZ } from "../scene/section.ts";
import type { P2, SectionProfile } from "../scene/section.ts";
import { getMaterial } from "./materials/stylized.ts";
import { getSpec } from "./materials/registry.ts";
import type { MaterialTier } from "./materials/registry.ts";

export type SectionMode = "look" | "id";
/** Flat identification colours of the ID pass. */
export const SECTION_ID = { soil: 0x808080, topsoil: 0x00ff00, dig: 0xff0000, fill: 0x0000ff } as const;
export const HATCH_PITCH_M = 0.2; // spacing across the stripes, in world metres: anchored, so they do not swim
export const HATCH_DUTY = 0.35; // share of each pitch that is stripe
const DIG_LINE = "#8A5A36", FILL_LINE = "#346F9E"; // UI guide §2.2
const LIFT_HATCH_M = 0.02, LIFT_LINE_M = 0.03; // toward the viewer, so a hatch is not z-fighting the face under it

export interface SectionViewOptions {
  mode: SectionMode;
  tier?: MaterialTier;
  /** Which face this is: the two camera-facing sides read apart by their soil colour. */
  face: "section" | "front";
  /** Unit vector (east, north) pointing out of the heightfield from this edge. */
  outward: [number, number];
  showDigFill: boolean;
}

/** A band between a lower and an upper curve as a triangle strip along the edge. */
function band(p: SectionProfile, lower: number[] | number, upper: number[]): THREE.BufferGeometry {
  const n = p.s.length, pos = new Float32Array(n * 2 * 3), index: number[] = [];
  for (let i = 0; i < n; i++) {
    const lo = typeof lower === "number" ? lower : lower[i]!;
    pos.set(toWorldXYZ(p.edge, p.s[i]!, lo), i * 6);
    pos.set(toWorldXYZ(p.edge, p.s[i]!, upper[i]!), i * 6 + 3);
    if (i > 0) { const a = (i - 1) * 2; index.push(a, a + 2, a + 1, a + 1, a + 2, a + 3); }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.setIndex(index);
  g.computeVertexNormals();
  return g;
}

function polygons(p: SectionProfile, polys: P2[][]): THREE.BufferGeometry {
  const g = new THREE.ShapeGeometry(polys.map(poly => new THREE.Shape(poly.map(([s, z]) => new THREE.Vector2(s, z)))));
  const a = g.getAttribute("position") as THREE.BufferAttribute;
  for (let i = 0; i < a.count; i++) {
    const [x, y, z] = toWorldXYZ(p.edge, a.getX(i), a.getY(i));
    a.setXYZ(i, x, y, z);
  }
  a.needsUpdate = true;
  g.computeVertexNormals();
  return g;
}

/**
 * Stripes in world metres. `right` is the viewer's right on this face (x, z of three), so dig is +45° ("/")
 * and fill −45° ("\") however the edge runs. The spacing across the stripes is HATCH_PITCH_M.
 */
export function hatchMaterial(kind: "dig_hatch" | "fill_hatch", right: [number, number], tier: MaterialTier = "stylized"): MeshBasicNodeMaterial {
  const dig = kind === "dig_hatch";
  const along = dot(positionWorld.xz, uniform(new THREE.Vector2(right[0], right[1])));
  const t = (dig ? along.sub(positionWorld.y) : along.add(positionWorld.y)).div(HATCH_PITCH_M * Math.SQRT2);
  const stripe = fract(t).lessThan(HATCH_DUTY);
  const line = new THREE.Color(dig ? DIG_LINE : FILL_LINE), ground = new THREE.Color(getSpec(kind, tier).base);
  const material = new MeshBasicNodeMaterial({ side: THREE.DoubleSide });
  material.colorNode = select(stripe, vec3(line.r, line.g, line.b), vec3(ground.r, ground.g, ground.b));
  material.userData.kind = kind;
  material.userData.owned = true;
  return material;
}

const flat = (hex: number): THREE.MeshBasicMaterial => {
  const m = new THREE.MeshBasicMaterial({ color: hex, side: THREE.DoubleSide });
  m.userData.owned = true;
  return m;
};

/** Triangles must wind so the face looks out of the heightfield: with the registry's front-sided materials the other way is culled. */
function faceOutward(g: THREE.BufferGeometry, towardViewer: boolean): THREE.BufferGeometry {
  if (towardViewer) return g;
  const index = g.getIndex()!;
  for (let i = 0; i < index.count; i += 3) { const b = index.getX(i + 1), c = index.getX(i + 2); index.setX(i + 1, c); index.setX(i + 2, b); }
  index.needsUpdate = true;
  g.computeVertexNormals();
  return g;
}

/** Free what buildSectionFace made: its geometries and the materials it created, never the registry's shared ones. */
export function disposeSectionFace(group: THREE.Group): void {
  group.traverse(o => {
    if (!(o instanceof THREE.Mesh || o instanceof THREE.Line)) return;
    o.geometry.dispose();
    const m = o.material as THREE.Material;
    if (m.userData.owned === true) m.dispose();
  });
}

/** One face of the diorama: soil slab, topsoil band, and (optionally) the dig and fill hatches. */
export function buildSectionFace(p: SectionProfile, o: SectionViewOptions): THREE.Group {
  const tier = o.tier ?? "stylized", id = o.mode === "id";
  const group = new THREE.Group();
  group.name = `section-${o.face}`;
  const edgeLen = Math.hypot(p.edge.b[0] - p.edge.a[0], p.edge.b[1] - p.edge.a[1]);
  const dir3: [number, number] = [(p.edge.b[0] - p.edge.a[0]) / edgeLen, -(p.edge.b[1] - p.edge.a[1]) / edgeLen]; // x, z of three
  const out3: [number, number] = [o.outward[0], -o.outward[1]];
  const right: [number, number] = [out3[1], -out3[0]]; // forward (= -out) x up, seen from outside
  // dir x up = (-dz, 0, dx) in (x, y, z); the face looks outward when that points the same way as `out3`.
  const towardViewer = -dir3[1] * out3[0] + dir3[0] * out3[1] >= 0;
  const lift = (g: THREE.BufferGeometry, metres: number): THREE.BufferGeometry => {
    g.translate(o.outward[0] * metres, 0, -o.outward[1] * metres);
    return g;
  };
  const soilKind = o.face === "section" ? "section_face" : "front_face";
  const topKind = o.face === "section" ? "topsoil" : "topsoil_side";
  const soil = new THREE.Mesh(faceOutward(band(p, p.bottom, p.topsoilBase), towardViewer), id ? flat(SECTION_ID.soil) : getMaterial(soilKind, tier));
  const top = new THREE.Mesh(faceOutward(band(p, p.topsoilBase, p.design), towardViewer), id ? flat(SECTION_ID.topsoil) : getMaterial(topKind, tier));
  soil.name = "section-soil"; top.name = "section-topsoil";
  group.add(soil, top);
  if (o.showDigFill) {
    const { dig, fill } = cutBetween(p.s, p.existing, p.design);
    const hatch = (polys: P2[][], kind: "dig_hatch" | "fill_hatch"): void => {
      if (polys.length === 0) return; // one mesh and one material per kind
      const g = lift(faceOutward(polygons(p, polys), towardViewer), LIFT_HATCH_M);
      const m = new THREE.Mesh(g, id ? flat(kind === "dig_hatch" ? SECTION_ID.dig : SECTION_ID.fill) : hatchMaterial(kind, right, tier));
      m.name = kind;
      group.add(m);
    };
    hatch(dig, "dig_hatch");
    hatch(fill, "fill_hatch");
  }
  if (!id) { // the existing ground as a dotted ink line (dashed outline of the hatches comes with the ink pass)
    const pts = p.s.map((s, i) => new THREE.Vector3(...toWorldXYZ(p.edge, s, p.existing[i]!)).add(new THREE.Vector3(o.outward[0] * LIFT_LINE_M, 0, -o.outward[1] * LIFT_LINE_M)));
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineDashedMaterial({ color: 0x23352b, dashSize: 0.06, gapSize: 0.06 }));
    line.material.userData.owned = true;
    line.computeLineDistances();
    line.name = "section-existing-line";
    group.add(line);
  }
  return group;
}
