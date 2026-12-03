// The two pointer tools: ink (a freehand shape, reviewed by the engine) and brush (ground paint).
// Neither moves measured ground: ink makes a design object, brush a paint stroke.
import { createInk, strokeVerdict } from "../../../interact/freehand.ts";
import * as copy from "../../../hud/copy.ts";
import type { AppContext, Tool } from "../../surface.ts";
import type { Store } from "../../store.ts";
import { brushOp, mintId, today } from "./brush.ts";
import { groundOf, pickPoint } from "./ground.ts";
import { sessionOf } from "./session.ts";
import { activeOption, createPreviewClient, PreviewError } from "./preview.ts";

export const INK_TOOL = "paint-ink";
export const BRUSH_TOOL = "paint-brush";

function previewClient() {
  let projectId = "";
  try { projectId = (JSON.parse(localStorage.getItem("sp-active") ?? "null") as { id?: string } | null)?.id ?? ""; } catch { projectId = ""; }
  return createPreviewClient({
    projectId, fetchImpl: (url, init) => fetch(url, init),
    headers: { "X-Studio-Session": sessionStorage.getItem("slopepack-session") ?? "" },
  });
}

async function review(store: Store, cleanup: boolean): Promise<void> {
  const session = sessionOf(store);
  const start = session.review;
  if (!start) return;
  // The review is replaced, never edited, so the panel sees every change.
  const token = ++session.reviewSeq;
  session.review = { ...start, token, busy: true };
  session.message = null; session.notify();
  const current = (): boolean => session.review?.token === token;
  try {
    session.client ??= previewClient();
    const preview = await session.client.request({ option: activeOption(store.state.doc.options), stroke: start.stroke, cleanup });
    if (!current()) return; // only the newest answer is shown
    session.review = { ...session.review!, preview, cleanup, busy: false };
  } catch (error) {
    if (!current()) return;
    session.review = null;
    session.message = error instanceof PreviewError ? error.message : copy.paintCheckFailed;
  }
  session.notify();
}

/** Re-run the review with the cleaned shape or the raw stroke (the report's choice). */
export const reviewAgain = review;

function makeTool(id: string, onStroke: (points: [number, number][], misses: number, ctx: AppContext) => void): Tool {
  let ink: ReturnType<typeof createInk<PointerEvent>> | null = null;
  let current: ReturnType<typeof sessionOf> | null = null;
  return {
    id,
    down(e, ctx) {
      const session = sessionOf(ctx.store);
      const ground = groundOf(ctx);
      session.ground = ground;
      if (!ground) { session.message = copy.paintNoGround; session.notify(); return false; }
      current = session;
      ink = createInk<PointerEvent>((ev) => pickPoint(ground, ev));
      session.review = null; session.message = null;
      return ink.down(e);
    },
    move(e) { ink?.move(e); },
    up(e, ctx) {
      const done = ink?.up(e);
      ink = null;
      if (done) onStroke(done.points as [number, number][], done.misses, ctx);
      current?.notify();
    },
    cancel(ctx) {
      ink?.cancel(); ink = null;
      const session = sessionOf(ctx.store);
      session.review = null; session.message = null; session.notify();
    },
  };
}

export const inkTool: Tool = makeTool(INK_TOOL, (points, misses, ctx) => {
  const session = sessionOf(ctx.store);
  const why = strokeVerdict(points.length, misses);
  if (why) { session.message = why; session.notify(); return; }
  session.review = { stroke: points, preview: null, cleanup: true, busy: true, token: 0 };
  void review(ctx.store, true);
});

export const brushTool: Tool = makeTool(BRUSH_TOOL, (points, _misses, ctx) => {
  const session = sessionOf(ctx.store);
  if (points.length === 0) { session.message = copy.paintBrushMissed; session.notify(); return; }
  try {
    ctx.store.dispatch(brushOp(points, session.radiusM, session.brushClass, today(), mintId));
    session.message = null;
  } catch (error) {
    if (!(error instanceof Error)) throw error;
    session.message = error.message; // a stroke too big to store is refused in words
  }
});
