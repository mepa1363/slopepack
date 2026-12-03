// Plant tools: one tap plants one, a drag plants a hedge, a tap on a planting bed fills it. The mode
// is chosen in the panel; a press that cannot land on the ground returns false so the camera keeps it.
import type { AppContext, Tool } from "../../surface.ts";
import type { Pt } from "../../../interact/snap.ts";
import { snapPoint } from "../../../interact/snap.ts";
import { toAbsolute } from "./ground.ts";
import { plantSession, type PlantSession } from "./session.ts";

const MIN_HEDGE_M = 0.5;

function landing(e: PointerEvent, s: PlantSession): Pt | null {
  const g = s.ground;
  const local = g?.pick(e);
  if (!g || !local) return null;
  return snapPoint(toAbsolute(g, local), { frame: g.frame, segments: g.segments, free: e.altKey }).point;
}

/** Report a refusal in the panel, never silently. */
export const lastError = { message: null as string | null, listeners: new Set<() => void>() };
const report = (e: unknown): void => {
  lastError.message = e instanceof Error ? e.message : String(e);
  for (const l of lastError.listeners) l();
};
const clearError = (): void => { if (lastError.message !== null) { lastError.message = null; for (const l of lastError.listeners) l(); } };

export const plantTool: Tool = {
  id: "plant",
  down(e, ctx) {
    const s = plantSession(ctx);
    if (!s.ctl.species()) return false;
    const at = landing(e, s);
    if (!at) return false;
    s.dragFrom = at; s.dragTo = at;
    return true;
  },
  move(e, ctx) {
    const s = plantSession(ctx);
    if (!s.dragFrom || s.ctl.mode() !== "hedge") return;
    s.dragTo = landing(e, s) ?? s.dragTo;
    s.redraw?.();
  },
  up(e, ctx) {
    const s = plantSession(ctx);
    const from = s.dragFrom;
    const to = landing(e, s) ?? s.dragTo;
    s.dragFrom = null; s.dragTo = null;
    s.redraw?.();
    if (!from || !to) return;
    try {
      clearError();
      before(ctx, s);
      if (s.ctl.mode() === "single") s.ctl.single(from);
      else if (s.ctl.mode() === "hedge") {
        if (Math.hypot(to[0] - from[0], to[1] - from[1]) < MIN_HEDGE_M) throw new Error("Drag a longer line for a hedge.");
        s.ctl.hedge(from, to);
      } else {
        const bed = ctx.store.state.doc.objects.find((o) => o.kind === "planting" && contains(o.geometry_projected as { coordinates: Pt[][] }, from));
        if (!bed) throw new Error("Tap inside a planting bed.");
        s.ctl.fillBed(bed.id);
      }
      after(ctx, s);
    } catch (err) { s.arriving.clear(); report(err); }
  },
  cancel(ctx) {
    const s = plantSession(ctx);
    s.dragFrom = null; s.dragTo = null;
    s.redraw?.();
  },
};

/** Remember which plants exist before an action, so the layer can tell the new ones. */
function before(ctx: AppContext, s: PlantSession): void {
  s.arriving = new Set(ctx.store.state.doc.plants.map((p) => p.id));
}
function after(ctx: AppContext, s: PlantSession): void {
  const old = s.arriving;
  s.arriving = new Set(ctx.store.state.doc.plants.filter((p) => !old.has(p.id)).map((p) => p.id));
}

function contains(g: { coordinates: Pt[][] }, p: Pt): boolean {
  const ring = g.coordinates[0];
  let hit = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if (yi > p[1] !== yj > p[1] && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) hit = !hit;
  }
  return hit;
}
