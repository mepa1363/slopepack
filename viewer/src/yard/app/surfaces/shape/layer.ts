// The Shape scene layer: redraws the ghost when the design, the active option, the selection or the
// session (a dragged level, an outline being drawn, an overlay) changes. At most one draw a frame, the
// newest state winning. The drawing code is a lazy chunk. Outside the Shape verb the overlays are hidden;
// the graded ground stays, because it is the design.
import type { AppContext, SceneHost } from "../../surface.ts";
import { currentEngine, sessionOf } from "./session.ts";
import type { ShapeDraw, ShapeInput } from "./render.ts";

export function shapeLayer(host: SceneHost, ctx: AppContext): () => void {
  const { store } = ctx;
  const session = sessionOf(store);
  session.ground = ctx.ground;
  let drawn: ShapeDraw | null = null;
  let alive = true;
  let frame = 0;
  let loading: Promise<void> | null = null;
  let last = { doc: store.state.doc, active: store.state.active, selection: store.state.selection, verb: store.state.verb };

  const input = (): ShapeInput => {
    const s = store.state;
    const here = s.verb === "shape";
    const engine = currentEngine(store, session);
    const engineWalls = engine ? new Map(engine.walls.flatMap((w) => (w.max_height_m.value === null ? [] : [[w.id, w.max_height_m.value] as const]))) : null;
    return {
      doc: s.doc, active: s.active, override: session.override, pending: here ? session.pending : null,
      pendingClosed: session.pendingClosed,
      selected: s.selection[0] ?? null, overlay: here ? session.overlay : "none",
      contours: here && session.contours, flow: here && session.flow, engineWalls, committed: session.override === null,
    };
  };
  const draw = async (): Promise<void> => {
    frame = 0;
    if (!alive || !store.state.ready) return;
    try {
      if (!drawn) {
        loading ??= import("./render.ts").then((m) => { if (alive) drawn = m.createShapeDraw(host, ctx.ground); });
        await loading;
      }
      if (!alive || !drawn) return;
      session.preview = drawn.update(input());
      performance.measure("shape-ghost", "shape-start");
      performance.clearMarks("shape-start");
    } catch (error) {
      if (!(error instanceof Error)) throw error;
      session.preview = null; // a design that failed to grade shows no preview numbers
      session.message = error.message; // for example a stamp stored without its edges
    }
    session.notify();
  };
  const schedule = (): void => {
    if (frame || !alive) return;
    performance.mark("shape-start");
    frame = requestAnimationFrame(() => { void draw(); });
  };
  session.onRequest = schedule;
  const stop = store.subscribe(() => {
    const s = store.state;
    const changed = s.doc !== last.doc || s.active !== last.active || s.selection !== last.selection || s.verb !== last.verb;
    last = { doc: s.doc, active: s.active, selection: s.selection, verb: s.verb };
    if (changed) schedule();
  });
  schedule();
  return () => {
    alive = false;
    if (frame) cancelAnimationFrame(frame);
    session.onRequest = null;
    stop();
    drawn?.dispose(); drawn = null;
  };
}
