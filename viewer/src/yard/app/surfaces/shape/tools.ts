// Pointer tools: the level terrace, a path, steps, a mound or swale, and the rough sketch.
// Each builds one op and dispatches it; the numbers come from the kernel preview and then the engine.
import * as copy from "../../../hud/copy.ts";
import { heightAt } from "../../../interact/measure.ts";
import { createInk } from "../../../interact/freehand.ts";
import { createPadDraw, type PadDraw } from "../../../interact/pad-draw.ts";
import {
  bermOp, brushOp, mintId, padLevel, padOp, pathOp, ringProblem, stepsOp, today, type BermValues, type PathValues, type Pt, type StepsValues,
} from "../../../interact/shape.ts";
import { heightAtProjected } from "../../ground-data.ts";
import type { AppContext, Tool } from "../../surface.ts";
import { sessionOf } from "./session.ts";

export const PAD_TOOL = "shape-pad";
export const BRUSH_TOOL = "shape-brush";
export const PATH_TOOL = "shape-path";
export const BERM_TOOL = "shape-berm";
export const STEPS_TOOL = "shape-steps";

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
    if (level === null) throw new Error(copy.shapeNoGroundUnder);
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
    session.pendingClosed = true;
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

let stroke: ReturnType<typeof createInk<PointerEvent>> | null = null;

function strokeTool(id: string, opFor: (points: Pt[], ctx: AppContext, stampId: string) => unknown): Tool {
  return {
    id,
    down(e, ctx) {
      const session = sessionOf(ctx.store);
      session.message = null;
      session.pendingClosed = false;
      stroke = createInk<PointerEvent>((ev) => pointOf(ctx, ev));
      const started = stroke.down(e);
      session.pending = stroke.points.length ? [...stroke.points] as Pt[] : null;
      session.requestPreview();
      return started;
    },
    move(e, ctx) {
      stroke?.move(e);
      const session = sessionOf(ctx.store);
      if (!stroke) return;
      session.pending = stroke.points.length ? [...stroke.points] as Pt[] : null;
      session.pendingClosed = false;
      session.requestPreview();
    },
    up(e, ctx) {
      const done = stroke?.up(e);
      stroke = null;
      const session = sessionOf(ctx.store);
      session.pending = null;
      session.pendingClosed = true;
      if (!done) { session.requestPreview(); return; }
      try {
        const active = ctx.store.state.active;
        if (active === null) throw new Error(copy.shapeNoOption);
        const id = mintId();
        ctx.store.dispatch(opFor(done.points as Pt[], ctx, id));
        ctx.store.select([id]);
        session.message = null;
      } catch (error) {
        if (!(error instanceof Error)) throw error;
        session.message = error.message;
      }
      session.requestPreview();
      session.notify();
    },
    cancel(ctx) {
      stroke?.cancel();
      stroke = null;
      const session = sessionOf(ctx.store);
      session.pending = null;
      session.pendingClosed = true;
      session.requestPreview();
      session.notify();
    },
  };
}

const pathValues = (ctx: AppContext): PathValues => {
  const { width, regrade, touched } = sessionOf(ctx.store).path;
  return { width_m: width, regrade, touched };
};
const bermValues = (ctx: AppContext): BermValues => {
  const { height, width, touched } = sessionOf(ctx.store).berm;
  return { height_m: height, width_m: width, touched };
};
const stepValues = (ctx: AppContext): StepsValues => {
  const { width, touched } = sessionOf(ctx.store).steps;
  return { width_m: width, touched };
};

export const pathTool: Tool = strokeTool(PATH_TOOL, (points, ctx, id) => {
  const active = ctx.store.state.active;
  if (active === null) throw new Error(copy.shapeNoOption);
  return pathOp(points, pathValues(ctx), id, { option: active, at: today(), opId: mintId() });
});

export const bermTool: Tool = strokeTool(BERM_TOOL, (points, ctx, id) => {
  const active = ctx.store.state.active;
  if (active === null) throw new Error(copy.shapeNoOption);
  return bermOp(points, bermValues(ctx), id, { option: active, at: today(), opId: mintId() });
});

export const stepsTool: Tool = strokeTool(STEPS_TOOL, (points, ctx, id) => {
  const active = ctx.store.state.active;
  if (active === null) throw new Error(copy.shapeNoOption);
  return stepsOp(points, stepValues(ctx), id, { option: active, at: today(), opId: mintId() });
});

export function cancelDraw(ctx: AppContext): void {
  padTool.cancel?.(ctx);
  brushTool.cancel?.(ctx);
  pathTool.cancel?.(ctx);
  bermTool.cancel?.(ctx);
  stepsTool.cancel?.(ctx);
}
