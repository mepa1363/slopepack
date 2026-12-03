// The deck (M4-03, ported from studio/objects3d.ts). `deckLayout` is pure: local ENU metres (x east,
// y north), no three.js, so the numbers are tested under node. `buildDeck` returns geometry and a
// scene kind per part and never makes a material: the MaterialRegistry picks the look.
import * as THREE from "three";
import type { Point } from "../../../pack.ts";
import { roofGeometry, wallGeometry, type Ground } from "../massing.ts";
import type { SceneKind } from "../../catalog/kinds.ts";

/** Largest span between posts along a long edge (m). A drawing size, not a rule. */
export const DECK_POST_SPACING_M = 1.8;
export const DECK_THICKNESS_M = 0.18;
export const DECK_POST_RADIUS_M = 0.07;
export const DECK_BOARD_M = 0.14;
export const DECK_JOIST_SPACING_M = 0.4;

export interface DeckInput {
  /** Open ring, local metres. */
  ring: Point[];
  headingDeg: number;
  topAboveGround: number;
  /** The engine's floor level (relative to the origin) when known; it wins over the ground rule. */
  floorLevel?: number;
  rail: boolean;
  railHeight: number;
}
export interface DeckPost { x: number; y: number; base: number | null; top: number }
export interface DeckLayout {
  floor: number;
  /** The edge whose midpoint is highest on the ground (the uphill edge). */
  referenceEdge: [Point, Point];
  /** Floor minus the ground at the middle of the edge opposite the reference edge; null if unknown. */
  clearanceFarEnd: number | null;
  posts: DeckPost[];
  /** Joist lines (a, b) across the short direction. */
  joists: [Point, Point][];
  railTop: number | null;
}

const mid = (a: Point, b: Point): Point => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
const finite = (v: number): number | null => (Number.isFinite(v) ? v : null);

export function deckLayout(i: DeckInput, ground: Ground): DeckLayout {
  const n = i.ring.length;
  const edges: [Point, Point][] = i.ring.map((p, k) => [p, i.ring[(k + 1) % n]]);
  const heights = edges.map(([a, b]) => { const m = mid(a, b); return ground(m[0], m[1]); });
  // The uphill edge: the highest midpoint among those with a known ground height.
  let ref = -1;
  heights.forEach((h, k) => { if (Number.isFinite(h) && (ref < 0 || h > heights[ref])) ref = k; });
  const base = ref < 0 ? null : heights[ref];
  if (i.floorLevel == null && base == null) throw new Error("The ground under the deck is not known, so its level cannot be set.");
  const floor = i.floorLevel ?? base! + i.topAboveGround;
  const refEdge = edges[Math.max(ref, 0)];
  const far = ref < 0 || n !== 4 ? -1 : (ref + 2) % 4;
  const farGround = far < 0 ? null : finite(heights[far]);

  // Posts go along the two longest opposite edges (the long sides of the deck).
  const lens = edges.map(([a, b]) => Math.hypot(b[0] - a[0], b[1] - a[1]));
  const longest = n === 4 ? (lens[0] + lens[2] >= lens[1] + lens[3] ? [0, 2] : [1, 3]) : [];
  const posts: DeckPost[] = [];
  const joists: [Point, Point][] = [];
  for (const k of n === 4 ? longest : edges.keys()) {
    const [a, b] = edges[k], len = lens[k];
    if (len === 0) continue;
    const spans = Math.max(1, Math.ceil(len / DECK_POST_SPACING_M - 1e-9));
    for (let s = 0; s <= spans; s++) {
      const t = s / spans, x = a[0] + t * (b[0] - a[0]), y = a[1] + t * (b[1] - a[1]);
      posts.push({ x, y, base: finite(ground(x, y)), top: floor - DECK_THICKNESS_M });
    }
  }
  if (longest.length === 2) {
    const p = edges[longest[0]], q = edges[longest[1]];
    const len = Math.hypot(p[1][0] - p[0][0], p[1][1] - p[0][1]);
    const count = Math.max(1, Math.ceil(len / DECK_JOIST_SPACING_M));
    // Walk the first edge; the second runs the other way round the ring.
    for (let s = 0; s <= count; s++) {
      const t = s / count;
      const a: Point = [p[0][0] + t * (p[1][0] - p[0][0]), p[0][1] + t * (p[1][1] - p[0][1])];
      const b: Point = [q[1][0] + t * (q[0][0] - q[1][0]), q[1][1] + t * (q[0][1] - q[1][1])];
      joists.push([a, b]);
    }
  }
  return {
    floor, referenceEdge: refEdge, clearanceFarEnd: farGround == null ? null : floor - farGround,
    posts, joists, railTop: i.rail ? floor + i.railHeight : null,
  };
}

export interface DeckPart { kind: SceneKind; name: string; geometry: THREE.BufferGeometry }
export interface BuiltDeck { parts: DeckPart[]; posts: { at: THREE.Vector3; scale: THREE.Vector3 }[] }

/** three.js axes: x east, y up, z = -north. */
export function buildDeck(i: DeckInput, layout: DeckLayout): BuiltDeck {
  const bottoms = i.ring.map(() => layout.floor - DECK_THICKNESS_M);
  const parts: DeckPart[] = [
    { kind: "deck_side", name: "floor", geometry: wallGeometry(i.ring, bottoms, layout.floor) },
    { kind: "deck_top", name: "top", geometry: roofGeometry(i.ring, layout.floor, layout.floor) },
  ];
  const joist = layout.joists.map(([a, b]) => new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(a[0], layout.floor - DECK_THICKNESS_M, -a[1]), new THREE.Vector3(b[0], layout.floor - DECK_THICKNESS_M, -b[1])]));
  joist.forEach((g, k) => parts.push({ kind: "timber", name: `joist-${k}`, geometry: g }));
  const posts = layout.posts.map(p => {
    const b = p.base ?? p.top - 1, h = Math.max(0.05, p.top - b);
    return { at: new THREE.Vector3(p.x, b + h / 2, -p.y), scale: new THREE.Vector3(DECK_POST_RADIUS_M, h, DECK_POST_RADIUS_M) };
  });
  return { parts, posts };
}
