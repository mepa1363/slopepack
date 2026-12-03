// One controller per store, shared by the panel, the tools, the keys and the scene layer.
import type { AppContext } from "../../surface.ts";
import type { Store } from "../../store.ts";
import { createBuildController, type BuildController, type SiteInfo } from "./controller.ts";
import { createSfx, browserContext, SOUNDS } from "../../../audio/sfx.ts";
import { groundOf, type Ground } from "./ground.ts";

export interface BuildSession { ctl: BuildController; ground: Ground | null; lastPlaced: string | null; redraw: (() => void) | null; error: string | null }
const sessions = new WeakMap<Store, BuildSession>();
const mint = (): string => crypto.randomUUID().replaceAll("-", "");
const today = (): string => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const errorListeners = new Set<() => void>();
export const onBuildError = (fn: () => void): (() => void) => { errorListeners.add(fn); return () => { errorListeners.delete(fn); }; };
/** Run a handler; a refusal is shown in the panel, never lost in the console. */
export function attempt(ctx: AppContext, fn: () => void): void {
  const s = buildSession(ctx);
  try { fn(); s.error = null; } catch (e) { s.error = e instanceof Error ? e.message : String(e); }
  for (const l of errorListeners) l();
}

export function buildSession(ctx: AppContext): BuildSession {
  let s = sessions.get(ctx.store);
  if (!s) {
    const self: BuildSession = { ctl: null as unknown as BuildController, ground: null, lastPlaced: null, redraw: null, error: null };
    const site: SiteInfo = {
      get frame() { return self.ground?.frame ?? null; },
      get segments() { return self.ground?.segments ?? []; },
    };
    self.ctl = createBuildController({ store: ctx.store, mint, today, site });
    sessions.set(ctx.store, self);
    s = self;
  }
  s.ground = groundOf(ctx) ?? s.ground;
  return s;
}

/** Place the parked ghost: one `add`, the pop, the sound, then hand over to the handles. Returns false when nothing is parked. */
export function placeNow(ctx: AppContext): boolean {
  const s = buildSession(ctx);
  if (!s.ctl.hasGhost()) return false;
  const id = s.ctl.place();
  s.lastPlaced = id;
  s.ctl.cancel();
  ctx.store.setTool("edit");
  s.redraw?.();
  void sfx().play("place");
  return true;
}

let player: ReturnType<typeof createSfx> | null = null;
/** The sound player: muted until the person turns it on, and the choice is kept. */
export function sfx(): ReturnType<typeof createSfx> {
  player ??= createSfx({ storage: localStorage, makeContext: browserContext, sounds: SOUNDS });
  return player;
}
