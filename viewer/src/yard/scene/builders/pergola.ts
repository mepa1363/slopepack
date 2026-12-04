// The pergola (M4-04, ported from studio/objects3d.ts). `pergolaLayout` is pure: local ENU metres
// (x east, y north), no three.js. Posts stand on the two long sides. The roof is level, at the
// ground under the centre plus `height`. `buildPergola` returns instance transforms and never
// makes a material. A missing ground height is left unset; the mesh drops a post by `height`
// only so the roof still has a leg, which is a drawing stand-in.
import * as THREE from "three";
import type { Point } from "../../../pack.ts";
import type { Ground } from "../massing.ts";

/** Drawing sizes (m), the studio pergola. None is a measurement. */
export const PERGOLA_POST_RADIUS_M = 0.07 * 1.4;
export const RAFTER_SPACING_M = 0.5;
export const BEAM_SCALE: [number, number] = [0.1, 0.16];
export const RAFTER_SCALE: [number, number] = [0.06, 0.07];
export const RAFTER_LIFT_M = 0.1;

export interface PergolaInput {
  /** Open ring, local metres. A rectangle: four corners. */
  ring: Point[];
  headingDeg: number;
  height: number;
  postSpacing: number;
}
export interface PergolaPost { x: number; y: number; base: number | null }
export interface PergolaMember {
  x: number;
  y: number;
  /** Up, metres. */
  z: number;
  scale: [number, number, number];
  turn: number;
}
export interface PergolaLayout {
  /** Ground at the centre plus height. Null when that ground is unknown. */
  top: number | null;
  posts: PergolaPost[];
  beams: PergolaMember[];
  rafters: PergolaMember[];
}

const finite = (v: number): number | null => (Number.isFinite(v) ? v : null);

function spans(a: Point, b: Point, spacing: number): Point[] {
  const n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / spacing));
  return Array.from({ length: n + 1 }, (_, i): Point => {
    const t = i / n;
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
  });
}

/** The two long sides, each running the same direction. Null when the ring is not four corners. */
function longSides(ring: Point[]): [[Point, Point], [Point, Point]] | null {
  if (ring.length < 4) return null;
  const [p0, p1, p2, p3] = ring;
  return Math.hypot(p1[0] - p0[0], p1[1] - p0[1]) >= Math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    ? [[p0, p1], [p3, p2]]
    : [[p1, p2], [p0, p3]];
}

export function pergolaLayout(i: PergolaInput, ground: Ground): PergolaLayout {
  const empty: PergolaLayout = { top: null, posts: [], beams: [], rafters: [] };
  const sides = longSides(i.ring);
  if (!sides || !(i.postSpacing > 0)) return empty;
  const [[a, b], [c, d]] = sides;
  const cx = i.ring.reduce((s, p) => s + p[0], 0) / i.ring.length;
  const cy = i.ring.reduce((s, p) => s + p[1], 0) / i.ring.length;
  const gz = ground(cx, cy);
  const top = Number.isFinite(gz) ? gz + i.height : null;
  const posts = sides.flatMap(([p, q]) => spans(p, q, i.postSpacing)).map(([x, y]): PergolaPost => (
    { x, y, base: finite(ground(x, y)) }
  ));
  if (top == null) return { top, posts, beams: [], rafters: [] };
  const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const width = Math.hypot(c[0] - a[0], c[1] - a[1]);
  const turn = Math.PI - i.headingDeg * Math.PI / 180;
  const beams: PergolaMember[] = [[a, b], [c, d]].map(([p, q]) => ({
    x: (p[0] + q[0]) / 2, y: (p[1] + q[1]) / 2, z: top,
    scale: [BEAM_SCALE[0], BEAM_SCALE[1], length], turn,
  }));
  const count = Math.max(2, Math.floor(length / RAFTER_SPACING_M) + 1);
  const rafters: PergolaMember[] = Array.from({ length: count }, (_, k) => {
    const t = k / (count - 1);
    return {
      x: (a[0] + (b[0] - a[0]) * t + c[0] + (d[0] - c[0]) * t) / 2,
      y: (a[1] + (b[1] - a[1]) * t + c[1] + (d[1] - c[1]) * t) / 2,
      z: top + RAFTER_LIFT_M,
      scale: [width, RAFTER_SCALE[0], RAFTER_SCALE[1]],
      turn,
    };
  });
  return { top, posts, beams, rafters };
}

export interface PergolaInstance { at: THREE.Vector3; scale: THREE.Vector3; turn: number }
export interface BuiltPergola { posts: PergolaInstance[]; beams: PergolaInstance[]; rafters: PergolaInstance[] }

/** three.js axes: x east, y up, z = -north. */
export function buildPergola(i: PergolaInput, layout: PergolaLayout): BuiltPergola {
  if (layout.top == null) return { posts: [], beams: [], rafters: [] };
  const roof = layout.top;
  const posts = layout.posts.map((p) => {
    const base = p.base ?? roof - i.height;
    const h = Math.max(0.05, roof - base);
    return { at: new THREE.Vector3(p.x, base + h / 2, -p.y), scale: new THREE.Vector3(PERGOLA_POST_RADIUS_M, h, PERGOLA_POST_RADIUS_M), turn: 0 };
  });
  const member = (m: PergolaMember): PergolaInstance => (
    { at: new THREE.Vector3(m.x, m.z, -m.y), scale: new THREE.Vector3(...m.scale), turn: m.turn }
  );
  return { posts, beams: layout.beams.map(member), rafters: layout.rafters.map(member) };
}
