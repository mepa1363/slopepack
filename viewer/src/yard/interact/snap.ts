// Placement snapping (spec §6.1, ADR 0024). Pure maths in EPSG:2955 doubles: a vertex or an edge
// within EDGE_SNAP_M wins, then the grid of the house frame, then the raw pointer (Alt). The frame
// maths copies src/slopepack/drawing.py HouseFrame term for term, so both sides give the same bits.
export type Pt = [number, number];
export interface HouseFrame { origin: Pt; headingDeg: number }

export const GRID_M = 0.25;
export const EDGE_SNAP_M = 0.3;
export const ROTATE_STEP_DEG = 15;

function axes(f: HouseFrame): [Pt, Pt] {
  const h = f.headingDeg * Math.PI / 180;
  return [[Math.sin(h), Math.cos(h)], [-Math.cos(h), Math.sin(h)]];
}
export function toFrame(f: HouseFrame, p: Pt): Pt {
  const [u, v] = axes(f);
  const dx = p[0] - f.origin[0], dy = p[1] - f.origin[1];
  return [dx * u[0] + dy * u[1], dx * v[0] + dy * v[1]];
}
export function fromFrame(f: HouseFrame, p: Pt): Pt {
  const [u, v] = axes(f);
  return [f.origin[0] + p[0] * u[0] + p[1] * v[0], f.origin[1] + p[0] * u[1] + p[1] * v[1]];
}

export type SnapKind = "vertex" | "edge" | "grid" | "free";
export interface Snap { point: Pt; by: SnapKind }
export interface SnapOptions {
  /** The house frame, or null for a grid aligned to north. */
  frame: HouseFrame | null;
  segments: [Pt, Pt][];
  /** Alt held: no snapping. */
  free: boolean;
}

function nearestOnSegment(p: Pt, a: Pt, b: Pt): { point: Pt; dist: number; atEnd: boolean } {
  const dx = b[0] - a[0], dy = b[1] - a[1], len2 = dx * dx + dy * dy;
  const t = len2 === 0 ? 0 : Math.min(1, Math.max(0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2));
  const point: Pt = [a[0] + t * dx, a[1] + t * dy];
  return { point, dist: Math.hypot(p[0] - point[0], p[1] - point[1]), atEnd: t === 0 || t === 1 };
}

export function snapPoint(p: Pt, o: SnapOptions): Snap {
  if (o.free) return { point: p, by: "free" };
  let best: { point: Pt; dist: number; vertex: boolean } | null = null;
  for (const [a, b] of o.segments) {
    for (const v of [a, b]) {
      const d = Math.hypot(p[0] - v[0], p[1] - v[1]);
      if (d <= EDGE_SNAP_M && (!best || !best.vertex || d < best.dist)) best = { point: v, dist: d, vertex: true };
    }
  }
  if (best) return { point: best.point, by: "vertex" };
  for (const [a, b] of o.segments) {
    const n = nearestOnSegment(p, a, b);
    if (n.dist <= EDGE_SNAP_M && (!best || n.dist < best.dist)) best = { point: n.point, dist: n.dist, vertex: false };
  }
  if (best) return { point: best.point, by: "edge" };
  const frame: HouseFrame = o.frame ?? { origin: [0, 0], headingDeg: 0 };
  const [x, y] = toFrame(frame, p);
  return { point: fromFrame(frame, [Math.round(x / GRID_M) * GRID_M, Math.round(y / GRID_M) * GRID_M]), by: "grid" };
}

/** Heading in [0, 360) after turning by `step` degrees. */
export const turn = (deg: number, step = ROTATE_STEP_DEG): number => (((deg + step) % 360) + 360) % 360;
