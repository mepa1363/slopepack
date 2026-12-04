// The Light verb's state: the time and the look. One controller per app (made by the surface's scene layer),
// shared with the panel through `controllers.ts`. The viewport owns the sun and its one shadow map
// (`ctx.ground.setSun`); the controller only chooses the time. Time and look are view state, not design edits:
// nothing here calls `store.dispatch`. The look swaps materials and the sky only and never calls `setSun`,
// so the shadow study is the same in both looks at one quality tier.
import * as THREE from "three";
import { LOW_SUN_DEG, type SunDirection } from "../../../render/sun.ts";
import { rememberedTime } from "../../../hud/timebar.ts";
import type { Look } from "../../../render/post-plan.ts";
import { createLook, type LookMaterials, type LookSky } from "../../../render/look.ts";
import type { SceneHost } from "../../surface.ts";
import type { Store } from "../../store.ts";
import type { WebGPURenderer } from "three/webgpu";

export interface SunReading {
  altitudeDeg: number;
  azimuthDeg: number;
  up: boolean;
  note: "" | "low" | "below";
}

export interface LightController {
  /** The sun for the chosen time, or null when the lot's place is not known. */
  reading(): SunReading | null;
  placeKnown(): boolean;
  time(): { isoDate: string; minutes: number };
  setTime(isoDate: string, minutes: number): void;
  /** Resolves when the look is on screen; rejects (and keeps the old look) when its assets do not load. */
  setLook(look: Look): Promise<void>;
  subscribe(listener: () => void): () => void;
  dispose(): void;
}

export interface LightDeps {
  host: SceneHost;
  store: Store;
  /** `ctx.ground.setSun`: aims the app's one sun; null when the lot is not in EPSG:2955. */
  setSun(isoDate: string, minutes: number): SunDirection | null;
  /** The scene the look applies to; found above `host.root` when not given. */
  scene?: THREE.Scene;
  /** The renderer, when the app offers one: KTX2 loading for the realistic look needs it. */
  renderer?: WebGPURenderer;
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
  let when = rememberedTime();
  let current: SunReading | null = null;
  let disposed = false;
  const listeners = new Set<() => void>();

  const aim = (): void => {
    const sun = deps.setSun(when.isoDate, when.minutes);
    const up = sun !== null && sun.altitudeDeg > 0;
    current = sun === null ? null : {
      altitudeDeg: sun.altitudeDeg, azimuthDeg: sun.azimuthDeg, up,
      note: !up ? "below" : sun.altitudeDeg < LOW_SUN_DEG ? "low" : "",
    };
    host.invalidate();
    for (const l of [...listeners]) l();
  };

  const scene = (): THREE.Scene => {
    const found = deps.scene ?? sceneAbove(host.root);
    if (!found) throw new Error("the look needs the scene, which is not available");
    return found;
  };
  const resolution = (): "1k" | "2k" => (deps.phone || store.state.tier === "low" ? "1k" : "2k");
  const needRenderer = (): never => {
    if (!deps.renderer) throw new Error("the realistic look needs the renderer, which the app does not offer yet");
    return deps.renderer as never;
  };
  const loadMaterials = deps.loadMaterials ?? (async (): Promise<LookMaterials> => {
    const renderer = needRenderer();
    const { createRealisticMaterials } = await import("../../../render/materials/realistic.ts");
    const materials = createRealisticMaterials(renderer, resolution());
    const kinds = new Set<string>();
    scene().traverse((o) => { if (o instanceof THREE.Mesh && typeof o.userData.kind === "string") kinds.add(o.userData.kind); });
    await materials.load(kinds);
    return materials;
  });
  const loadSky = deps.loadSky ?? (async (): Promise<LookSky> => {
    const renderer = needRenderer();
    return (await import("../../../render/sky.ts")).loadSky(renderer, resolution());
  });
  let look: ReturnType<typeof createLook> | null = null;
  const bareInvalidate = host.invalidate.bind(host);
  // A layer rebuild adds stylized meshes and then asks for a frame. Re-apply before that frame.
  host.invalidate = () => {
    if (look?.current === "realistic") look.sync();
    bareInvalidate();
  };
  const looks = (): ReturnType<typeof createLook> =>
    (look ??= createLook({ scene: scene(), invalidate: () => host.invalidate(), loadMaterials, loadSky }));

  aim();
  return {
    reading: () => current,
    placeKnown: () => current !== null,
    time: () => ({ ...when }),
    setTime(isoDate, minutes) { if (disposed) return; when = { isoDate, minutes }; aim(); },
    async setLook(next) {
      await looks().set(next);
      if (!disposed) store.setLook(next);
    },
    subscribe(listener) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    dispose() {
      disposed = true;
      host.invalidate = bareInvalidate;
      look?.dispose();
      listeners.clear();
    },
  };
}
