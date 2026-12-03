// The two pointer tools: the level terrace (a pad) and the rough sketch (a concept brush stroke).
// Both build one op and dispatch it; the numbers come from the kernel preview and then the engine.
import * as copy from "../../../hud/copy.ts";
import { heightAt } from "../../../interact/measure.ts";
import { createInk } from "../../../interact/freehand.ts";
import { createPadDraw, type PadDraw } from "../../../interact/pad-draw.ts";
import { brushOp, mintId, padLevel, padOp, ringProblem, today, type Pt } from "../../../interact/shape.ts";
import { heightAtProjected } from "../../ground-data.ts";
import type { AppContext, Tool } from "../../surface.ts";
import { sessionOf } from "./session.ts";

export const PAD_TOOL = "shape-pad";
export const BRUSH_TOOL = "shape-brush";

const pointOf = (ctx: AppContext, e: { clientX: number; clientY: number }): Pt | null => {
  const p = ctx.ground.pick(e);
  return p ? [p.east, p.north] : null;
};

/** Close the outline into a terrace: one `add` op, then select it. A refusal is shown in words. */
export function commitPad(ring: Pt[], ctx: AppContext): void {
  const { store } = ctx;
  const session = sessionOf(store);
  session.pending = null;
  const active = store.state.active;
  try {
    if (active === null) throw new Error(copy.shapeNoOption);
    const problem = ringProblem(ring);
    if (problem) throw new Error(problem);
    const level = padLevel(ring, heightAtProjected(ctx.ground, heightAt));
    if (level === null) throw new Error("There is no ground under that shape to level a terrace on.");
    const id = mintId();
    store.dispatch(padOp(ring, level, id, { option: active, at: today(), opId: mintId() }));
    store.select([id]);
    session.message = null;
  } catch (error) {
    if (!(error instanceof Error)) throw error;
    session.message = error.message;
  }
  session.requestPreview();
  session.notify();
}

let padDraw: PadDraw = createPadDraw();
const screenOf = (e: PointerEvent): Pt => [e.clientX, e.clientY];

export const padTool: Tool = {
  id: PAD_TOOL,
  down(e, ctx) {
    const at = pointOf(ctx, e);
    const session = sessionOf(ctx.store);
    if (!at) { session.message = copy.shapeNoGround; session.notify(); return false; }
    session.message = null;
    padDraw.down(screenOf(e), at);
    return true;
  },
  move(e, ctx) {
    const at = pointOf(ctx, e);
    if (!at) return;
    padDraw.move(screenOf(e), at);
    const session = sessionOf(ctx.store);
    session.pending = padDraw.dragging && padDraw.corners.length === 2
      ? [padDraw.corners[0]!, [padDraw.corners[1]![0], padDraw.corners[0]![1]], padDraw.corners[1]!, [padDraw.corners[0]![0], padDraw.corners[1]![1]]]
      : [...padDraw.corners];
    session.requestPreview();
  },
  up(e, ctx) {
    const at = pointOf(ctx, e);
    const session = sessionOf(ctx.store);
    if (!at) { session.pending = null; session.requestPreview(); return; }
    const ring = padDraw.up(screenOf(e), at);
    if (ring) commitPad(ring, ctx);
    else { session.pending = [...padDraw.corners]; session.requestPreview(); session.notify(); }
  },
  cancel(ctx) {
    padDraw.cancel();
    const session = sessionOf(ctx.store);
    session.pending = null; session.override = null; session.requestPreview(); session.notify();
  },
};

/** Enter finishes a clicked outline. */
export function finishPad(ctx: AppContext): void {
  const ring = padDraw.finish();
  if (ring) commitPad(ring, ctx);
}

let ink: ReturnType<typeof createInk<PointerEvent>> | null = null;

export const brushTool: Tool = {
  id: BRUSH_TOOL,
  down(e, ctx) {
    const session = sessionOf(ctx.store);
    session.message = null;
    ink = createInk<PointerEvent>((ev) => pointOf(ctx, ev));
    return ink.down(e);
  },
  move(e) { ink?.move(e); },
  up(e, ctx) {
    const done = ink?.up(e);
    ink = null;
    const session = sessionOf(ctx.store);
    if (!done) return;
    try {
      const active = ctx.store.state.active;
      if (active === null) throw new Error(copy.shapeNoOption);
      if (done.points.length < 2) throw new Error(copy.shapeTooShort);
      const { mode, radius, strength, touched } = session.brush;
      ctx.store.dispatch(brushOp(done.points as Pt[], { mode, radius_m: radius, strength_m: strength, touched }, mintId(), { option: active, at: today(), opId: mintId() }));
      session.message = null;
    } catch (error) {
      if (!(error instanceof Error)) throw error;
      session.message = error.message;
    }
    session.requestPreview();
    session.notify();
  },
  cancel(ctx) { ink?.cancel(); ink = null; sessionOf(ctx.store).notify(); },
};
