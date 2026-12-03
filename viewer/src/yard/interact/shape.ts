// Shape verb: pure pointer-to-geometry logic (M3-11). No DOM, no renderer. The ghost is previewed with
// the grading kernel and replaced by the engine's value; nothing here is a number the user is shown as measured.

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
