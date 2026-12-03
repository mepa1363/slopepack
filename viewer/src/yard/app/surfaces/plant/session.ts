// One plant controller per store, shared by the panel, the tools, the keys and the scene layer.
import type { AppContext } from "../../surface.ts";
import type { Store } from "../../store.ts";
import { createPlantController, type PlantController, type SiteInfo } from "./controller.ts";
import { groundOf, type Ground } from "./ground.ts";
import type { SunInputs, SunMap } from "./sun.ts";

export interface PlantSession {
  ctl: PlantController;
  ground: (Ground & { sun?: SunInputs }) | null;
  /** The ids placed by the last action: the layer grows them in, then clears this. */
  arriving: Set<string>;
  years: number;
  month: number;
  sun: SunMap | null;
  /** The line of a hedge drag, in EPSG:2955, while the pointer is down. */
  dragFrom: [number, number] | null;
  dragTo: [number, number] | null;
  redraw: (() => void) | null;
  /** Called when years, month or the sun map changed. */
  restyle: (() => void) | null;
}
const sessions = new WeakMap<Store, PlantSession>();
const mint = (): string => crypto.randomUUID().replaceAll("-", "");
const today = (): string => new Date().toISOString().slice(0, 10);

export function plantSession(ctx: AppContext): PlantSession {
  let s = sessions.get(ctx.store);
  if (!s) {
    const self: PlantSession = {
      ctl: null as unknown as PlantController, ground: null, arriving: new Set(), years: 0, month: 6, sun: null,
      dragFrom: null, dragTo: null, redraw: null, restyle: null,
    };
    const site: SiteInfo = {
      get frame() { return self.ground?.frame ?? null; },
      get segments() { return self.ground?.segments ?? []; },
    };
    self.ctl = createPlantController({ store: ctx.store, mint, today, site });
    sessions.set(ctx.store, self);
    s = self;
  }
  s.ground = (groundOf(ctx) as PlantSession["ground"]) ?? s.ground;
  return s;
}
export { today };
