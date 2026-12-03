// One plant controller per store, shared by the panel, the tools, the keys and the scene layer.
import type { AppContext } from "../../surface.ts";
import type { Store } from "../../store.ts";
import { createPlantController, type PlantController, type SiteInfo } from "./controller.ts";
import { groundOf, type Ground } from "./ground.ts";
import type { SunInputs, SunMap } from "./sun.ts";

export interface PlantSession {
  ctl: PlantController;
  ground: (Ground & { sun?: SunInputs }) | null;
  /** Set just before a placement dispatch: the layer grows in the plants that are new in that rebuild. */
  growNext: boolean;
  years: number;
  month: number;
  sun: SunMap | null;
  /** Called when the sun map changes. */
  onSun: (() => void) | null;
  /** The line of a hedge drag, in EPSG:2955, while the pointer is down. */
  dragFrom: [number, number] | null;
  dragTo: [number, number] | null;
  redraw: (() => void) | null;
  /** Called when years, month or the sun map changed. */
  restyle: (() => void) | null;
}
const sessions = new WeakMap<Store, PlantSession>();
const mint = (): string => crypto.randomUUID().replaceAll("-", "");
const today = (): string => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export function plantSession(ctx: AppContext): PlantSession {
  let s = sessions.get(ctx.store);
  if (!s) {
    const self: PlantSession = {
      ctl: null as unknown as PlantController, ground: null, growNext: false, years: 0, month: 6, sun: null, onSun: null,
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
