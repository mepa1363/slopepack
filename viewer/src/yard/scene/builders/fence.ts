// The fence (M4-04, ported from studio/objects3d.ts). `fenceLayout` is pure: local ENU metres
// (x east, y north), no three.js, so the numbers are tested under node. A step panel has one level
// top, the ground at its uphill post plus `height`. A rake panel's top follows the ground.
// `buildFence` returns geometry per panel and a post list, and never makes a material.
import * as THREE from "three";
import type { Point } from "../../../pack.ts";
import type { MaterialKind } from "../../catalog/kinds.ts";
import type { Ground } from "../massing.ts";

/** Default panel length (m). A drawing size, the same number as objects.py FENCE_PANEL_M. */
export const FENCE_PANEL_M = 2.4;
/** Post radius (m) and how far a post stands above the panel. Drawing sizes. */
export const FENCE_POST_RADIUS_M = 0.05;
export const FENCE_POST_CAP_M = 0.1;

export type FenceFollow = "step" | "rake";
export interface FenceInput {
  /** Polyline, local metres. */
  line: Point[];
  height: number;
  follow: FenceFollow;
  panelM: number;
}
export interface FenceSample { x: number; y: number; ground: number | null }
export interface FencePanel {
  from: number;
  to: number;
  length: number;
  a: Point;
  b: Point;
  /** Step: one level top. Rake: null, the top follows the ground at each point. */
  top: number | null;
  /** Points along the panel, including both posts. */
  samples: FenceSample[];
}
export interface FencePost { x: number; y: number; base: number | null; top: number | null }
export interface FenceLayout { panels: FencePanel[]; posts: FencePost[] }

const finite = (v: number): number | null => (Number.isFinite(v) ? v : null);

/** Whole panels of `panelM`, then a short last one. Same split as slopepack.objects.fence_panels. */
function panelSpans(length: number, panel: number): [number, number][] {
  if (!(length > 0) || !(panel > 0)) return [];
  const n = Math.ceil(length / panel - 1e-9);
  return Array.from({ length: n }, (_, i) => {
    const from = i * panel;
    return [from, Math.min(from + panel, length)];
  });
}

interface Seg { a: Point; b: Point; len: number; start: number }

function segments(line: Point[]): Seg[] {
  const out: Seg[] = [];
  let start = 0;
  for (let i = 1; i < line.length; i++) {
    const a = line[i - 1], b = line[i];
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    out.push({ a, b, len, start });
    start += len;
  }
  return out;
}

function pointAt(segs: Seg[], dist: number): Point {
  if (segs.length === 0) return [0, 0];
  const last = segs[segs.length - 1];
  const total = last.start + last.len;
  if (dist <= 0) return segs[0].a;
  if (dist >= total) return last.b;
  for (const s of segs) {
    if (dist <= s.start + s.len) {
      const t = s.len === 0 ? 0 : (dist - s.start) / s.len;
      return [s.a[0] + t * (s.b[0] - s.a[0]), s.a[1] + t * (s.b[1] - s.a[1])];
    }
  }
  return last.b;
}

/** Start, every bend strictly inside the span, and the end. */
function samples(segs: Seg[], from: number, to: number): Point[] {
  const pts: Point[] = [];
  const push = (p: Point): void => {
    const last = pts[pts.length - 1];
    if (!last || last[0] !== p[0] || last[1] !== p[1]) pts.push(p);
  };
  push(pointAt(segs, from));
  for (const s of segs) {
    const chain = s.start + s.len;
    if (chain > from + 1e-9 && chain < to - 1e-9) push(s.b);
  }
  push(pointAt(segs, to));
  return pts;
}

export function fenceLayout(i: FenceInput, ground: Ground): FenceLayout {
  const segs = segments(i.line);
  const total = segs.reduce((s, seg) => s + seg.len, 0);
  const panels: FencePanel[] = panelSpans(total, i.panelM).map(([from, to]) => {
    const a = pointAt(segs, from), b = pointAt(segs, to);
    const sampled = samples(segs, from, to).map((p): FenceSample => ({ x: p[0], y: p[1], ground: finite(ground(p[0], p[1])) }));
    const ga = sampled[0]?.ground ?? null, gb = sampled[sampled.length - 1]?.ground ?? null;
    // Level top: the higher post sets it. Unknown ground at either post leaves the top unset.
    const top = i.follow === "step" && ga != null && gb != null ? Math.max(ga, gb) + i.height : null;
    return { from, to, length: to - from, a, b, top, samples: sampled };
  });
  const atPost = (chain: number): FencePost => {
    const [x, y] = pointAt(segs, chain);
    const base = finite(ground(x, y));
    const neighbours = panels.filter((p) => Math.abs(p.from - chain) < 1e-6 || Math.abs(p.to - chain) < 1e-6);
    const levels = neighbours.map((p) => p.top).filter((t): t is number => t != null);
    const crown = i.follow === "step"
      ? (levels.length ? Math.max(...levels) : null)
      : (base == null ? null : base + i.height);
    return { x, y, base, top: crown == null ? null : crown + FENCE_POST_CAP_M };
  };
  const chains = panels.length ? [panels[0].from, ...panels.map((p) => p.to)] : [];
  return { panels, posts: chains.map(atPost) };
}

export interface FencePart { kind: MaterialKind; name: string; geometry: THREE.BufferGeometry }
export interface FenceInstance { at: THREE.Vector3; scale: THREE.Vector3; turn: number }
export interface BuiltFence { parts: FencePart[]; posts: FenceInstance[] }

function ribbon(pts: { x: number; north: number; bottom: number; top: number }[]): THREE.BufferGeometry | null {
  if (pts.length < 2) return null;
  const positions: number[] = [];
  for (const p of pts) positions.push(p.x, p.bottom, -p.north, p.x, p.top, -p.north);
  const index: number[] = [];
  for (let k = 0; k + 1 < pts.length; k++) {
    const a = 2 * k;
    index.push(a, a + 2, a + 1, a + 1, a + 2, a + 3);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setIndex(index);
  geometry.computeVertexNormals();
  return geometry;
}

/** three.js axes: x east, y up, z = -north. */
export function buildFence(i: FenceInput, layout: FenceLayout): BuiltFence {
  const parts: FencePart[] = [];
  layout.panels.forEach((panel, k) => {
    const pts = panel.samples.flatMap((p) => {
      if (p.ground == null) return [];
      const top = i.follow === "step" ? panel.top : p.ground + i.height;
      if (top == null) return [];
      return [{ x: p.x, north: p.y, bottom: p.ground, top }];
    });
    const geometry = ribbon(pts);
    if (geometry) parts.push({ kind: "fence", name: `panel-${k}`, geometry });
  });
  const posts = layout.posts.flatMap((p) => {
    if (p.base == null || p.top == null || p.top <= p.base) return [];
    const h = p.top - p.base;
    return [{ at: new THREE.Vector3(p.x, p.base + h / 2, -p.y), scale: new THREE.Vector3(FENCE_POST_RADIUS_M, h, FENCE_POST_RADIUS_M), turn: 0 }];
  });
  return { parts, posts };
}
