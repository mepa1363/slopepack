// Build tools: "place" parks the ghost where the pointer is (press, drag, release); "edit" grabs a
// handle of the selected object. A press that hits neither returns false, so the camera keeps it.
import type { AppContext, Tool } from "../../surface.ts";
import type { Handle } from "../../../interact/handles.ts";
import type { Pt } from "../../../interact/snap.ts";
import { toAbsolute, type Ground } from "./ground.ts";
import { attempt, buildSession } from "./session.ts";

const GRAB_M = 0.5;
const PX_PER_M = 100;

function point(e: PointerEvent, ctx: AppContext): { ground: Ground; at: Pt } | null {
  const ground = buildSession(ctx).ground;
  if (!ground) return null;
  const local = ground.pick(e);
  return local ? { ground, at: toAbsolute(ground, local) } : null;
}

let drag: { id: string; handle: Handle; start: Pt; startY: number; centre: Pt } | null = null;

export const placeTool: Tool = {
  id: "place",
  down(e, ctx) {
    const s = buildSession(ctx);
    if (!s.ctl.picked()) return false;
    const hit = point(e, ctx);
    if (!hit) return false;
    s.ctl.move(hit.at, { alt: e.altKey });
    s.redraw?.();
    return true;
  },
  move(e, ctx) {
    const hit = point(e, ctx);
    if (!hit) return;
    const s = buildSession(ctx);
    s.ctl.move(hit.at, { alt: e.altKey });
    s.redraw?.();
  },
  cancel(ctx) {
    const s = buildSession(ctx);
    s.ctl.cancel();
    s.redraw?.();
  },
};

export const editTool: Tool = {
  id: "edit",
  down(e, ctx) {
    const s = buildSession(ctx);
    const id = ctx.store.state.selection[0];
    const hit = point(e, ctx);
    if (!id || !hit) return false;
    const handles = s.ctl.handles(id);
    const centre = handles.find((h) => h.type === "rotate")?.at ?? hit.at;
    let best: Handle | null = null, bestD = GRAB_M;
    for (const h of handles) {
      const d = h.type === "rotate"
        ? Math.abs(Math.hypot(hit.at[0] - h.at[0], hit.at[1] - h.at[1]) - h.radius)
        : Math.hypot(hit.at[0] - h.at[0], hit.at[1] - h.at[1]);
      if (d < bestD) { best = h; bestD = d; }
    }
    if (!best) return false;
    const grab = Math.atan2(hit.at[0] - centre[0], hit.at[1] - centre[1]) * 180 / Math.PI;
    s.ctl.beginHandle(id, best, best.type === "rotate" ? grab : 0);
    drag = { id, handle: best, start: hit.at, startY: e.clientY, centre };
    return true;
  },
  move(e, ctx) {
    if (!drag) return;
    const s = buildSession(ctx);
    const h = drag.handle;
    if (h.type === "height") {
      s.ctl.dragHandle((drag.startY - e.clientY) / PX_PER_M, { fine: e.shiftKey, free: e.altKey });
    } else {
      const hit = point(e, ctx);
      if (!hit) return;
      if (h.type === "rotate") {
        s.ctl.dragHandle(Math.atan2(hit.at[0] - drag.centre[0], hit.at[1] - drag.centre[1]) * 180 / Math.PI, { free: e.altKey });
      } else {
        const n: Pt = h.type === "edge" ? h.normal : [1, 0];
        s.ctl.dragHandle((hit.at[0] - drag.start[0]) * n[0] + (hit.at[1] - drag.start[1]) * n[1], { free: e.altKey });
      }
    }
  },
  up(_e, ctx) {
    if (!drag) return;
    drag = null;
    const s = buildSession(ctx);
    attempt(ctx, () => { s.ctl.endHandle(); });
    s.redraw?.();
  },
  cancel(ctx) {
    drag = null;
    buildSession(ctx).ctl.abortHandle();
  },
};
