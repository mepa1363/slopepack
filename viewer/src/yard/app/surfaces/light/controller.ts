// The Light verb's state: the sun rig, the time, the look. One controller per app (created by the surface's
// scene layer), shared with the panel through `controllers.ts`. Time and look are view state, not design edits:
// nothing here calls `store.dispatch`. The look swaps materials and the sky only; the sun rig is never touched
// by it, so the shadow study is the same in both looks at one quality tier.
import * as THREE from "three";
import { rememberedTime } from "../../../hud/timebar.ts";
import type { Look } from "../../../render/post-plan.ts";
import { createLook, type LookMaterials, type LookSky } from "../../../render/look.ts";
import { TIERS } from "../../../render/tiers.ts";
import type { SceneHost } from "../../surface.ts";
import type { Store } from "../../store.ts";
import type { LightRenderer } from "./env.ts";
import type { SunPlace } from "./place.ts";
import { createSunRig, fitBox, readSun, type SunReading } from "./sun-rig.ts";

export interface LightController {
  /** The sun for the chosen time, or null when the lot's place is not known. */
  reading(): SunReading | null;
  placeKnown(): boolean;
  time(): { isoDate: string; minutes: number };
  setPlace(place: SunPlace | { reason: string }): void;
  setTime(isoDate: string, minutes: number): void;
  /** Resolves when the look is on screen; rejects (and keeps the old look) when its assets do not load. */
  setLook(look: Look): Promise<void>;
  rigSnapshot(): unknown;
  subscribe(listener: () => void): () => void;
  dispose(): void;
}

export interface LightDeps {
  host: SceneHost;
  store: Store;
  /** The scene the look applies to; found above `host.root` when not given. */
  scene?: THREE.Scene;
  /** The renderer, when the app offers one: shadows need it on, and so does KTX2 loading. */
  renderer?: LightRenderer;
  place?: SunPlace | { reason: string };
  phone?: boolean;
  loadMaterials?: () => Promise<LookMaterials>;
  loadSky?: () => Promise<LookSky>;
}

function sceneAbove(object: THREE.Object3D): THREE.Scene | null {
  for (let o: THREE.Object3D | null = object; o; o = o.parent) if (o instanceof THREE.Scene) return o;
  return null;
}

export function createLightController(deps: LightDeps): LightController {
  const { host, store } = deps;
  const rig = createSunRig(TIERS[store.state.tier].shadowMap);
  host.root.add(rig.group);
  if (deps.renderer) deps.renderer.shadowMap.enabled = true;
  let place: SunPlace | { reason: string } = deps.place ?? { reason: "not loaded" };
  let when = rememberedTime();
  let current: SunReading | null = null;
  const listeners = new Set<() => void>();
  const notify = (): void => { for (const l of [...listeners]) l(); };

  const refit = (): void => {
    current = "latitude" in place ? readSun(place, when.isoDate, when.minutes) : null;
    if (current) rig.apply(current, fitBox(host.root));
    host.invalidate();
    notify();
  };

  const scene = (): THREE.Scene => {
    const found = deps.scene ?? sceneAbove(host.root);
    if (!found) throw new Error("the look needs the scene, which is not available");
    return found;
  };
  const resolution = (): "1k" | "2k" => (deps.phone || store.state.tier === "low" ? "1k" : "2k");
  const loadMaterials = deps.loadMaterials ?? (async (): Promise<LookMaterials> => {
    const renderer = deps.renderer as never;
    if (!renderer) throw new Error("the realistic look needs the renderer, which is not available");
    const { createRealisticMaterials } = await import("../../../render/materials/realistic.ts");
    const materials = createRealisticMaterials(renderer, resolution());
    const kinds = new Set<string>();
    scene().traverse((o) => { if (o instanceof THREE.Mesh && typeof o.userData.kind === "string") kinds.add(o.userData.kind); });
    await materials.load(kinds);
    return materials;
  });
  const loadSky = deps.loadSky ?? (async (): Promise<LookSky> => {
    const renderer = deps.renderer as never;
    if (!renderer) throw new Error("the realistic look needs the renderer, which is not available");
    return (await import("../../../render/sky.ts")).loadSky(renderer, resolution());
  });
  let look: ReturnType<typeof createLook> | null = null;
  const looks = (): ReturnType<typeof createLook> =>
    (look ??= createLook({ scene: scene(), invalidate: () => host.invalidate(), loadMaterials, loadSky }));

  let seen = store.state.doc;
  const stop = store.subscribe(() => {
    if (store.state.doc === seen) return; // selection, tool and look changes do not move the shadow
    seen = store.state.doc;
    queueMicrotask(refit);
  });
  refit();

  return {
    reading: () => current,
    placeKnown: () => "latitude" in place,
    time: () => ({ ...when }),
    setPlace(next) { place = next; refit(); },
    setTime(isoDate, minutes) { when = { isoDate, minutes }; refit(); },
    async setLook(next) {
      await looks().set(next);
      store.setLook(next);
    },
    rigSnapshot: () => rig.snapshot(),
    subscribe(listener) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    dispose() {
      stop();
      look?.dispose();
      host.root.remove(rig.group);
      listeners.clear();
    },
  };
}
