// Juice (spec R-GF3, UI guide §8): the placement pop, the plant grow-in, and `prefers-reduced-motion`.
// Pure curves and durations, no three.js and no DOM, so Node tests them with a fake clock. With reduced
// motion every duration is 0: the final state is set at once and exactly one frame is requested.
import type { FrameLoop } from "./loop.ts";

/** Durations in milliseconds (UI guide §8). Chip settle is an opacity change, not motion, so reduced motion keeps it at 0 too. */
export const MOTION = { popMs: 180, growMs: 600, groundMs: 250, chipMs: 350 } as const;
export type Durations = { [K in keyof typeof MOTION]: number };

export const durations = (reduced: boolean): Durations =>
  reduced ? { popMs: 0, growMs: 0, groundMs: 0, chipMs: 0 } : { ...MOTION };

const easeOut = (t: number): number => 1 - (1 - t) * (1 - t);
const POP_FROM = 0.6, POP_PEAK = 1.06, POP_PEAK_AT = 0.6;

/** Scale of a placed object: 0.6 up to 1.06 and settling to 1 (UI guide §8). `t` is 0..1. */
export function popScale(t: number): number {
  if (t <= 0) return POP_FROM;
  if (t >= 1) return 1;
  if (t < POP_PEAK_AT) return POP_FROM + (POP_PEAK - POP_FROM) * easeOut(t / POP_PEAK_AT);
  return POP_PEAK + (1 - POP_PEAK) * easeOut((t - POP_PEAK_AT) / (1 - POP_PEAK_AT));
}

/** Grow-in: from the nursery size (a share of full) to full size. `t` is 0..1. */
export const growScale = (t: number, nursery: number): number => (t >= 1 ? 1 : nursery + (1 - nursery) * easeOut(Math.max(0, t)));

type Query = (q: string) => { matches: boolean };
/** True when the user asked for less motion. Pass `window.matchMedia`; with none (no DOM) motion is on. */
export function prefersReducedMotion(match?: Query): boolean {
  return match ? match("(prefers-reduced-motion: reduce)").matches : false;
}

/** Run `curve(t)` for `ms` on the loop, ending at t = 1. With 0 ms it sets the end state and asks for one frame. */
export function animate(loop: FrameLoop, ms: number, curve: (t: number) => void): () => void {
  if (ms <= 0) {
    curve(1);
    loop.invalidate();
    return () => {};
  }
  let start: number | null = null;
  return loop.tween(now => {
    start ??= now;
    const t = Math.min(1, (now - start) / ms);
    curve(t);
    return t < 1;
  });
}

/** The pop of a newly placed object: `set` receives the scale each frame. Returns a canceller (undo or delete during the pop). */
export const animatePlacement = (loop: FrameLoop, set: (scale: number) => void, reduced: boolean): (() => void) =>
  animate(loop, durations(reduced).popMs, t => set(popScale(t)));

/** The grow-in of a new plant, from `nursery` (a share of full size) to 1 over 600 ms. */
export const animateGrowIn = (loop: FrameLoop, set: (scale: number) => void, nursery: number, reduced: boolean): (() => void) =>
  animate(loop, durations(reduced).growMs, t => set(growScale(t, nursery)));
