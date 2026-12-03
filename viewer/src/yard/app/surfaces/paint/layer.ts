// The Paint scene layer: redraws the ground paint and the grass when the document changes (not on
// selection, tool or look changes). The heavy drawing code is a lazy chunk.
import type { SceneHost, AppContext } from "../../surface.ts";
import { groundOf } from "./ground.ts";
import { sessionOf } from "./session.ts";
import type { PaintDraw } from "./render.ts";

export function paintLayer(host: SceneHost, ctx: AppContext): () => void {
  const session = sessionOf(ctx.store);
  let drawn: PaintDraw | null = null;
  let previousPaint = ctx.store.state.doc.paint;
  let alive = true;
  let generation = 0;
  const redraw = async (): Promise<void> => {
    const mine = ++generation;
    session.ground = groundOf(ctx);
    session.message = null;
    drawn?.dispose();
    drawn = null;
    const ground = session.ground;
    const doc = ctx.store.state.doc;
    if (!ground || !doc.paint) { host.invalidate(); return; }
    const { drawPaint } = await import("./render.ts");
    if (!alive || mine !== generation) return;
    const phone = typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches;
    drawn = drawPaint(doc, ground, host, ctx.store.state.tier, phone);
    if (drawn.message) { session.message = drawn.message; session.notify(); }
  };
  const stop = ctx.store.subscribe(() => {
    const doc = ctx.store.state.doc;
    const hadGround = session.ground !== null;
    if (!hadGround) session.ground = groundOf(ctx);
    const arrived = !hadGround && session.ground !== null;
    // Only paint changes (or the ground arriving) redraw: a plant move must not rebuild the terrain shader.
    if (doc.paint === previousPaint && !arrived) return;
    previousPaint = doc.paint;
    void redraw();
  });
  void redraw();
  return () => { alive = false; stop(); drawn?.dispose(); drawn = null; };
}
