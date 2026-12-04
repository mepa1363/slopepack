// Shape verb: pure pointer-to-geometry logic (M3-11). No DOM, no renderer. The ghost is previewed with
// the grading kernel and replaced by the engine's value; nothing here is a number the user is shown as measured.

import * as copy from "../hud/copy.ts";
import {
  DEFAULT_PATH_CROSS_PCT, DEFAULT_STEP_LANDING_N, DEFAULT_STEP_RISER_M, DEFAULT_STEP_TREAD_M, MAX_BRUSH_POINTS, MAX_EDGES,
} from "../doc/stamps.ts";
import { meanGround, type HeightAt } from "./drawn-ops.ts";

export type Pt = [number, number];

/** The default level step (plan M3-11). UI guide §5.8 suggests 0.10 m by default and 0.05 m with Shift: owner's call. */
export const LEVEL_STEP_M = 0.05;
/** The ghost eases to a new level over this long (plan M3-11). */
export const EASE_MS = 250;

/** A counter-clockwise rectangle from two opposite corners (a drag). */
export function rectRing(a: Pt, b: Pt): Pt[] {
  const x0 = Math.min(a[0], b[0]), x1 = Math.max(a[0], b[0]);
  const y0 = Math.min(a[1], b[1]), y1 = Math.max(a[1], b[1]);
  if (!(x1 > x0 && y1 > y0)) throw new Error("a pad needs an area: the two corners share an x or a y");
  return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
}

/**
 * Clicked corners. A click within `closeTolM` of the first corner (after at least 3 corners) closes the
 * pad and is dropped, because it only says "done".
 */
export function clickPolygon(clicks: readonly Pt[], closeTolM = 0.3): { ring: Pt[]; closed: boolean } {
  const points = clicks.filter((p, k) => k === 0 || Math.hypot(p[0] - clicks[k - 1]![0], p[1] - clicks[k - 1]![1]) > 1e-9); // a double-click adds no corner
  if (points.length >= 4) {
    const first = points[0]!, last = points[points.length - 1]!;
    if (Math.hypot(last[0] - first[0], last[1] - first[1]) <= closeTolM) return { ring: points.slice(0, -1), closed: true };
  }
  return { ring: [...points], closed: false };
}

/** Snap to a step in whole millimetres (halves go up), so 1.075 m at 0.05 m goes to 1.10 m and float noise cannot decide it. */
export function snapLevel(raw: number, step = LEVEL_STEP_M): number {
  if (!(Number.isFinite(raw) && step > 0)) throw new Error("snapLevel needs a finite level and a step above 0");
  const stepMm = Math.round(step * 1000);
  if (stepMm < 1) throw new Error("snapLevel steps are whole millimetres or more");
  return (Math.round(Math.round(raw * 1000) / stepMm) * stepMm) / 1000;
}

export interface DragContext {
  /** The stamp being edited. */
  id: string;
  /** YYYY-MM-DD */
  at: string;
  /** A fresh 32-hex id (ADR 0029 D14). */
  mintId: () => string;
}

/**
 * Dragging a level handle. `move` only changes the local ghost level; the document sees nothing until
 * `end`, which returns one `update` op (so the drag is one undo step), or null when the level did not change.
 */
export class LevelDrag {
  private level: number;
  private readonly start: number;
  private readonly ctx: DragContext;
  private readonly step: number;

  constructor(startLevel: number, ctx: DragContext, step = LEVEL_STEP_M) {
    this.start = this.level = snapLevel(startLevel, step); // a grab that never leaves the start makes no op
    this.ctx = ctx;
    this.step = step;
  }

  /** The snapped level for a raw pointer height; the ghost is drawn at it. */
  move(raw: number): number {
    return (this.level = snapLevel(raw, this.step));
  }

  private done = false;

  /** One op for the whole drag, once. */
  end(): unknown | null {
    if (this.done || this.level === this.start) return null;
    this.done = true;
    return {
      op: "update", op_id: this.ctx.mintId(), origin: "hand", at: this.ctx.at, id: this.ctx.id,
      note: "level dragged on the handle",
      values: { level_m: { v: this.level, src: "user" } },
    };
  }
}

/** Flip edge `k` between wall ("w") and batter ("b"). `count` is the ring's edge count when `edges` is unset (all walls). */
export function toggleEdge(edges: string | undefined, k: number, count = edges?.length ?? 0): string {
  const base = edges ?? "w".repeat(count);
  if (!Number.isInteger(k) || k < 0 || k >= base.length) throw new Error(`edge ${k} is not one of the ${base.length} edges`);
  return base.slice(0, k) + (base[k] === "w" ? "b" : "w") + base.slice(k + 1);
}

/** The eased level `ms` after a change started; the end value from EASE_MS on, or at once under reduced motion. */
export function easeLevel(from: number, to: number, ms: number, reducedMotion = false): number {
  if (reducedMotion || ms >= EASE_MS) return to;
  const t = Math.max(0, ms) / EASE_MS;
  const eased = t * t * (3 - 2 * t); // smoothstep
  return from + (to - from) * eased;
}

// ---- Op builders for the Shape surface (M3-11b). Pure: they build ops; the store applies them. ----

export interface OpMeta {
  option?: string;
  /** YYYY-MM-DD */
  at: string;
  /** A fresh 32-hex id for the op (ADR 0029 D14). */
  opId: string;
}

/** The pad's starting level: the mean existing ground under it, snapped to the level step; null with no ground. */
export function padLevel(ring: readonly Pt[], heightAt: HeightAt): number | null {
  const mean = meanGround(ring as [number, number][], heightAt);
  return mean === null ? null : snapLevel(mean);
}

const cross = (o: Pt, a: Pt, b: Pt): number => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);

function segmentsCross(a: Pt, b: Pt, c: Pt, d: Pt): boolean {
  const d1 = cross(a, b, c), d2 = cross(a, b, d), d3 = cross(c, d, a), d4 = cross(c, d, b);
  return d1 * d2 < 0 && d3 * d4 < 0;
}

/** Signed area (m2); positive for a counter-clockwise ring. */
export function ringArea(ring: readonly Pt[]): number {
  let s = 0;
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i]!, b = ring[(i + 1) % ring.length]!;
    s += a[0] * b[1] - b[0] * a[1];
  }
  return s / 2;
}

/** Why a pad outline cannot be stored, in a sentence, or null. `ring` is open (no repeated first point). */
export function ringProblem(ring: readonly Pt[]): string | null {
  if (ring.length < 3) return copy.shapeProblemCorners;
  if (ring.length > MAX_EDGES) return copy.shapeProblemSimplify;
  if (Math.abs(ringArea(ring)) < 1e-6) return copy.shapeProblemNoArea;
  const n = ring.length;
  for (let i = 0; i < n; i++)
    for (let j = i + 1; j < n; j++) {
      if (j === i + 1 || (i === 0 && j === n - 1)) continue; // neighbours share a corner
      if (segmentsCross(ring[i]!, ring[(i + 1) % n]!, ring[j]!, ring[(j + 1) % n]!)) return copy.shapeProblemCrosses;
    }
  return null;
}

const base = (m: OpMeta) => ({ op_id: m.opId, origin: "hand" as const, at: m.at });

/** Add a terrace stamp. It carries no `edges` or `batter_ratio`: applying the op writes the defaults, labelled so. */
export function padOp(ring: readonly Pt[], level: number, id: string, m: OpMeta & { option: string }): unknown {
  const closed = [...ring.map((p) => [p[0], p[1]]), [ring[0]![0], ring[0]![1]]];
  return {
    op: "add", ...base(m), target: "stamp", id, kind: "terrace", option: m.option,
    note: "drawn pad, level = mean of the existing ground snapped to 0.05 m (preview)",
    geometry_projected: { type: "Polygon", coordinates: [closed] },
    values: { level_m: { v: level, src: "default" } },
  };
}

export interface StampLike { id: string; params: { level_m: { value: unknown }; edges: { value: unknown } } }

/** One step up or down: a user-set level, so a single undo restores it. */
export function levelStepOp(stamp: StampLike, dir: 1 | -1, m: OpMeta): unknown {
  const level = snapLevel(Number(stamp.params.level_m.value) + dir * LEVEL_STEP_M);
  return { op: "update", ...base(m), id: stamp.id, note: "level step", values: { level_m: { v: level, src: "user" } } };
}

/** Flip edge `k` between wall and batter. */
export function edgesOp(stamp: StampLike, k: number, m: OpMeta): unknown {
  const edges = toggleEdge(String(stamp.params.edges.value), k);
  return { op: "update", ...base(m), id: stamp.id, note: "edge changed", values: { edges: { v: edges, src: "user" } } };
}

const compass = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"];

/** A name for each edge: the compass side it faces (outward normal), numbered when two share a side. Orientation-aware. */
export function edgeNames(ring: readonly Pt[]): string[] {
  const sign = ringArea(ring) >= 0 ? 1 : -1;
  const sides = ring.map((a, i) => {
    const b = ring[(i + 1) % ring.length]!;
    const nx = sign * (b[1] - a[1]), ny = -sign * (b[0] - a[0]); // outward for a counter-clockwise ring
    const deg = (Math.atan2(nx, ny) * 180) / Math.PI;
    return compass[Math.round(((deg + 360) % 360) / 45) % 8]!;
  });
  const seen = new Map<string, number>();
  const total = new Map<string, number>();
  for (const s of sides) total.set(s, (total.get(s) ?? 0) + 1);
  return sides.map((s) => {
    const k = (seen.get(s) ?? 0) + 1;
    seen.set(s, k);
    return total.get(s)! > 1 ? `${s} ${k}` : s;
  });
}

function dpKeep(points: readonly Pt[], tol: number): Pt[] {
  const keep = new Array<boolean>(points.length).fill(false);
  keep[0] = keep[points.length - 1] = true;
  const stack: [number, number][] = [[0, points.length - 1]];
  while (stack.length) {
    const [lo, hi] = stack.pop()!;
    let far = -1, best = tol;
    const a = points[lo]!, b = points[hi]!;
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    for (let i = lo + 1; i < hi; i++) {
      const p = points[i]!;
      const d = len === 0 ? Math.hypot(p[0] - a[0], p[1] - a[1]) : Math.abs(cross(a, b, p)) / len;
      if (d > best) { best = d; far = i; }
    }
    if (far >= 0) { keep[far] = true; stack.push([lo, far], [far, hi]); }
  }
  return points.filter((_, i) => keep[i]);
}

/** Douglas-Peucker from 1 cm, doubling the tolerance until the stroke has at most `max` points. Ends are kept. */
export function simplifyStroke(points: readonly Pt[], max = MAX_BRUSH_POINTS): Pt[] {
  if (points.length <= 2) return points.map((p) => [p[0], p[1]]);
  let tol = 0.01;
  let out = dpKeep(points, tol);
  while (out.length > max) out = dpKeep(points, (tol *= 2));
  return out;
}

export interface BrushValues { mode: "raise" | "lower"; radius_m: number; strength_m: number; touched: { radius: boolean; strength: boolean } }

/** One concept-brush stroke (raise or lower; smooth is not built). Values the user did not choose are labelled `default`. */
export function brushOp(points: readonly Pt[], v: BrushValues, id: string, m: OpMeta & { option: string }): unknown {
  if (points.length < 2) throw new Error(copy.shapeTooShort);
  const line = simplifyStroke(points);
  const src = (touched: boolean) => (touched ? "user" : "default");
  return {
    op: "add", ...base(m), target: "brush", id, kind: "concept_brush", option: m.option,
    note: "rough sketch stroke (idea only, excluded from checks)",
    geometry_projected: { type: "LineString", coordinates: line },
    values: {
      mode: { v: v.mode, src: "user" },
      radius_m: { v: v.radius_m, src: src(v.touched.radius) },
      strength_m: { v: v.strength_m, src: src(v.touched.strength) },
    },
  };
}

export interface PathValues { width_m: number; regrade: boolean; touched: { width: boolean; regrade: boolean } }
export interface BermValues { height_m: number; width_m: number; touched: { height: boolean; width: boolean } }
export interface StepsValues { width_m: number; touched: { width: boolean } }

const srcOf = (touched: boolean): "user" | "default" => (touched ? "user" : "default");

function lineOf(points: readonly Pt[]): Pt[] {
  if (points.length < 2) throw new Error(copy.shapeTooShort);
  return simplifyStroke(points);
}

/** Add a path stamp along a centreline. The cross-slope target stays the engine default (2 %). */
export function pathOp(points: readonly Pt[], v: PathValues, id: string, m: OpMeta & { option: string }): unknown {
  return {
    op: "add", ...base(m), target: "stamp", id, kind: "path", option: m.option, note: "drawn path",
    geometry_projected: { type: "LineString", coordinates: lineOf(points) },
    values: {
      width_m: { v: v.width_m, src: srcOf(v.touched.width) },
      max_cross_slope_pct: { v: DEFAULT_PATH_CROSS_PCT, src: "default" },
      regrade: { v: v.regrade, src: srcOf(v.touched.regrade) },
    },
  };
}

/** Add a berm. A negative `height_m` is a swale; there is no separate mound kind. */
export function bermOp(points: readonly Pt[], v: BermValues, id: string, m: OpMeta & { option: string }): unknown {
  return {
    op: "add", ...base(m), target: "stamp", id, kind: "berm", option: m.option, note: "drawn mound or swale",
    geometry_projected: { type: "LineString", coordinates: lineOf(points) },
    values: {
      height_m: { v: v.height_m, src: srcOf(v.touched.height) },
      width_m: { v: v.width_m, src: srcOf(v.touched.width) },
    },
  };
}

/** Add steps. Riser, tread and landings stay the engine defaults; only the width can be chosen here. */
export function stepsOp(points: readonly Pt[], v: StepsValues, id: string, m: OpMeta & { option: string }): unknown {
  return {
    op: "add", ...base(m), target: "stamp", id, kind: "steps", option: m.option, note: "drawn steps",
    geometry_projected: { type: "LineString", coordinates: lineOf(points) },
    values: {
      max_riser_m: { v: DEFAULT_STEP_RISER_M, src: "default" },
      tread_m: { v: DEFAULT_STEP_TREAD_M, src: "default" },
      width_m: { v: v.width_m, src: srcOf(v.touched.width) },
      landing_every_n: { v: DEFAULT_STEP_LANDING_N, src: "default" },
    },
  };
}

/** A fresh 32-hex id (ADR 0029 D14). */
export const mintId = (): string => crypto.randomUUID().replaceAll("-", "");

/** Today as YYYY-MM-DD in the local calendar. */
export function today(now: Date = new Date()): string {
  const p = (v: number): string => String(v).padStart(2, "0");
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}
