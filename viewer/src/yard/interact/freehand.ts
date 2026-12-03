// Freehand drawing in the 3D yard (ADR 0024, homeowner P3): pure helpers with no DOM and no three.js,
// so they run under plain node (tests/yard/freehand.test.ts). The viewer only captures the stroke and shows
// the engine's report; it computes no geometry and no number. The ink interaction is written here
// for Studio and imports nothing from the frozen spatial modules.
import type { Point } from "../../pack.ts";
import type { ObjectKind } from "../../studio/types.ts";

/** Samples closer than this (m) to the last kept one are skipped. Sampling density, not cleanup. */
export const MIN_SAMPLE_STEP_M = 0.05;
/** A stroke needs at least this many hits on the terrain (ADR 0024). */
export const MIN_HITS = 3;
/** The server accepts at most this many points. */
export const MAX_SAMPLES = 2000;

export interface DrawCorrection { step: string; words: string; size_m: number }
export interface DrawReport {
  headline: string;
  closed: boolean;
  gap_m: number;
  kept_raw: boolean;
  total_change_m: number;
  corrections: DrawCorrection[];
  flags: string[];
}
export interface DrawPreview {
  geometry: { type: "Polygon"; coordinates: Point[][] } | { type: "LineString"; coordinates: Point[] };
  closed: boolean;
  allowed_kinds: ObjectKind[];
  report: DrawReport;
}

/** Keep ``p`` when it is far enough from the last kept sample and the cap is not reached. */
export function addSample(points: Point[], p: Point): boolean {
  const last = points[points.length - 1];
  if (points.length >= MAX_SAMPLES) return false;
  if (last && Math.hypot(p[0] - last[0], p[1] - last[1]) < MIN_SAMPLE_STEP_M) return false;
  points.push(p);
  return true;
}

/** Why a stroke cannot be used, in plain words, or null when it can. A miss is a sample whose ray
 * did not reach the ground: it is dropped, never guessed. */
export function strokeVerdict(hits: number, misses: number): string | null {
  if (hits >= MIN_HITS) return null;
  return misses > 0
    ? `Only ${hits} point${hits === 1 ? "" : "s"} of that stroke touched the ground (${misses} missed it). Draw on the terrain and try again.`
    : "That stroke was too short. Press, draw the shape and let go.";
}

/** The cleaned shape as a plain list of points (a polygon's ring without the repeated end point). */
export function previewPoints(g: DrawPreview["geometry"]): Point[] {
  return g.type === "Polygon" ? g.coordinates[0].slice(0, -1) : g.coordinates;
}

export interface Ink<E> {
  /** Press: starts a stroke when none is under way and the pointer is the primary one. */
  down(e: E): boolean;
  /** Move: extends the stroke (primary pointer only). */
  move(e: E): void;
  /** Release of the primary pointer: takes a last sample and ends the stroke; null when none was under way. */
  up(e: E): { points: Point[]; misses: number } | null;
  /** Abandon the stroke without reporting it (Escape, tool change). */
  cancel(): void;
  readonly active: boolean;
  readonly points: readonly Point[];
}

/**
 * The stroke state machine: no DOM, no three.js. `pick` turns a pointer event into a ground point (a ray
 * cast to the terrain), or null when the ray misses; a miss is counted, never guessed. A second finger
 * (a pinch) cannot start or extend a stroke.
 */
export function createInk<E extends { isPrimary: boolean }>(pick: (e: E) => Point | null): Ink<E> {
  let stroke: { points: Point[]; misses: number } | null = null;
  const sample = (e: E): void => {
    if (!stroke) return;
    const p = pick(e);
    if (p) addSample(stroke.points, p);
    else stroke.misses++;
  };
  return {
    down(e) {
      if (stroke || !e.isPrimary) return false;
      stroke = { points: [], misses: 0 };
      sample(e);
      return true;
    },
    move(e) {
      if (stroke && e.isPrimary) sample(e);
    },
    up(e) {
      if (!stroke || !e.isPrimary) return null; // a second finger lifting does not end the stroke
      sample(e);
      const done = stroke;
      stroke = null;
      return done;
    },
    cancel() {
      stroke = null;
    },
    get active() {
      return stroke !== null;
    },
    get points() {
      return stroke?.points ?? [];
    },
  };
}
