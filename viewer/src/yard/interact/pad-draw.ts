// Drawing a pad (M3-11b): drag a rectangle, or click corners and close on the first one (or press Enter).
// A pure state machine over ground points in projected metres; the tool owns the pointer events.
import { clickPolygon, rectRing, type Pt } from "./shape.ts";

/** A drag longer than this (screen px) is a rectangle; a shorter one is a corner click. */
export const DRAG_PX = 6;

export interface PadDraw {
  /** The corners placed so far (clicked mode) or the rectangle's two corners while dragging. */
  readonly corners: readonly Pt[];
  readonly dragging: boolean;
  down(screen: Pt, ground: Pt): void;
  move(screen: Pt, ground: Pt): void;
  /** Returns the finished ring (open, counter-clockwise for a rectangle), or null while still drawing. */
  up(screen: Pt, ground: Pt): Pt[] | null;
  /** Enter: close the clicked corners when there are at least 3, else null. */
  finish(): Pt[] | null;
  cancel(): void;
}

export function createPadDraw(): PadDraw {
  let clicks: Pt[] = [];
  let start: { screen: Pt; ground: Pt } | null = null;
  let rect = false;
  let last: Pt | null = null;
  return {
    get corners() { return rect && start && last ? [start.ground, last] : clicks; },
    get dragging() { return rect; },
    down(screen, ground) { start = { screen, ground }; rect = false; last = ground; },
    move(screen, ground) {
      if (!start) return;
      last = ground;
      if (!rect && Math.hypot(screen[0] - start.screen[0], screen[1] - start.screen[1]) > DRAG_PX) rect = true;
    },
    up(_screen, ground) {
      const s = start;
      start = null;
      if (!s) return null;
      if (rect) {
        rect = false;
        const from = s.ground;
        clicks = [];
        try { return rectRing(from, ground); } catch { return null; } // a flat drag has no area
      }
      clicks.push(ground);
      const poly = clickPolygon(clicks);
      if (poly.closed) { clicks = []; return poly.ring; }
      return null;
    },
    finish() {
      const poly = clickPolygon(clicks);
      const ring = poly.ring;
      if (ring.length < 3) return null;
      clicks = [];
      return ring;
    },
    cancel() { clicks = []; start = null; rect = false; last = null; },
  };
}
