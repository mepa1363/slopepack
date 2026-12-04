// The app's 3D viewport (APP-01, APP-03): renderer adapter, on-demand frame loop, the terrain, the
// Orbit/Plan/Walk camera rig, the sun with one shadow map, the post pipeline, CSS2D labels and the
// ground pick. A lost WebGPU device is replaced at once; WebGL 2 waits until the context is restored.
// Surfaces get `host` (a layer group) and `ground` (terrain, camera, pick, sun); they never see
// this file. Numbers never come from the drawn mesh: they come from the full-resolution Terrain.
import {
  Box3, DirectionalLight, HemisphereLight, Group, PerspectiveCamera, Scene, Vector3, type Camera,
} from "three/webgpu";
import { relativeHeightAt } from "../../probe.ts";
import { createRenderer, rendererChoice, type RenderAdapter } from "../render/adapter.ts";
import { createLabelLayer } from "../render/labels.ts";
import { createLoop } from "../render/loop.ts";
import { createWorld } from "../render/exaggeration.ts";
import { buildGpuTerrain } from "../render/terrain.ts";
import { aimLight, localToUtc, sunDirection, toThreeDirection, type SunDirection } from "../render/sun.ts";
import { chooseTier, TIERS, type Tier } from "../render/tiers.ts";
import { utm11nToLatLon } from "../render/utm.ts";
import { createRecovery } from "../../studio/recovery.ts";
import * as copy from "../hud/copy.ts";
import type { CameraRig } from "../interact/rig.ts";
import type { Post } from "../render/post.ts";
import { stylizedOutline, type Look } from "../render/post-plan.ts";
import { createPicker } from "./ground.ts";
import { groundSigma } from "./ground-data.ts";
import type { Site } from "./site.ts";
import type { Ground, SceneHost } from "./surface.ts";

export interface Viewport {
  readonly canvas: HTMLCanvasElement;
  readonly host: SceneHost;
  readonly ground: Ground;
  readonly tier: Tier;
  /** Resolves when the camera rig has loaded (or failed: `data-camera-rig` says which). */
  readonly rigReady: Promise<void>;
  /** Records the mounted layers on the canvas for tests and support (`data-layers`). */
  setLayers(verbs: string[]): void;
  /** Rebuild the post pipeline for this look. TRAA and SSR load only while it is realistic. */
  setPostLook(look: Look): void;
  dispose(): Promise<void>;
}

const SKY = 0xe7ebe3;
const SUN_INTENSITY = 1.4;
const DEFAULT_SUN = { isoDate: "2026-06-21", minutes: 16 * 60 };

export async function createViewport(container: HTMLElement, search: string, site: Site): Promise<Viewport> {
  const { terrain, pack } = site;
  const canvas = document.createElement("canvas");
  canvas.className = "yard-viewport-canvas";
  canvas.setAttribute("aria-hidden", "true");
  container.append(canvas);
  let adapter: RenderAdapter = await createRenderer(canvas, { choice: rendererChoice(search), clearColor: SKY });
  canvas.dataset.backend = adapter.backend;
  const phone = matchMedia("(pointer: coarse)").matches && Math.min(innerWidth, innerHeight) < 600;
  const tier = chooseTier({
    backend: adapter.backend, phone, microBenchMs: undefined,
    deviceMemory: (navigator as { deviceMemory?: number }).deviceMemory,
  });
  const scene = new Scene();
  const world = createWorld();
  const layers = new Group();
  layers.name = "yard-layers";
  const gpuTerrain = buildGpuTerrain(terrain, TIERS[tier].terrainCells);
  world.add(gpuTerrain.mesh, layers);
  scene.add(world);
  scene.add(new HemisphereLight(0xffffff, 0x555560, 1.1));
  const sunLight = new DirectionalLight(0xffffff, SUN_INTENSITY);
  sunLight.castShadow = true;
  scene.add(sunLight);

  // Terrain bounds as the camera box (x east, z = -north) and the drawn ground box for the shadow frustum.
  const box = { minX: terrain.x0, maxX: terrain.x0 + (terrain.width - 1) * terrain.cell, minZ: -terrain.y0, maxZ: -(terrain.y0 - (terrain.height - 1) * terrain.cell) };
  let lo = Infinity, hi = -Infinity;
  for (const h of terrain.z) if (Number.isFinite(h)) { lo = Math.min(lo, h); hi = Math.max(hi, h); }
  const parcel = new Box3(new Vector3(box.minX, Number.isFinite(lo) ? lo : 0, box.minZ), new Vector3(box.maxX, (Number.isFinite(hi) ? hi : 0) + 8, box.maxZ));
  canvas.dataset.planBox = JSON.stringify(box);

  const sunOk = pack.origin.crs === "EPSG:2955";
  const place = sunOk ? utm11nToLatLon(pack.origin.e, pack.origin.n) : null;
  if (sunOk) { adapter.renderer.shadowMap.enabled = true; gpuTerrain.mesh.receiveShadow = true; }
  else sunLight.intensity = SUN_INTENSITY;

  let disposed = false;
  let lost = false;
  let camera: Camera = new PerspectiveCamera(42, 1, 0.1, 5000);
  (camera as PerspectiveCamera).position.set((box.minX + box.maxX) / 2 + 30, 40, (box.minZ + box.maxZ) / 2 + 40);
  camera.lookAt((box.minX + box.maxX) / 2, 0, (box.minZ + box.maxZ) / 2);
  let rig: CameraRig | null = null;
  let postModule: typeof import("../render/post") | null = null;
  let post: Post | null = null;
  let postFor: Camera | null = null;
  let postLook: Look = "stylized";
  let look: Look = "stylized";
  let drawn = 0, sizedW = 0, sizedH = 0, postRequested = false;
  let sizedBy: RenderAdapter | null = null;
  const labels = createLabelLayer(container);

  const dropPost = (): void => { post?.dispose(); post = null; postFor = null; };
  const ensurePost = (): void => {
    if (!postModule || !rig || (postFor === camera && postLook === look)) return;
    dropPost();
    try {
      const ink = stylizedOutline(look);
      post = postModule.createPost(adapter.renderer, scene, camera, tier, { ink, look, dpr: devicePixelRatio });
      postFor = camera;
      postLook = look;
      canvas.dataset.post = post.nodes.includes("gtao") ? (ink ? "gtao+outline" : "gtao") : (ink ? "outline" : "scene");
      if (look === "realistic") {
        const built = post;
        // TRAA, and SSR on the high tier. Both imports sit inside post.ts, after the first frame.
        void built.enableRealistic().then(() => { if (post === built) loop.settle(built.settleFrames()); });
      }
    } catch (error) {
      console.error("post-processing is unavailable; drawing without it", error);
      dropPost();
      postModule = null;
      canvas.dataset.post = "failed";
    }
  };
  const drawFrame = (_now: number, dt: number): void => {
    if (disposed || lost || !canvas.clientWidth || !canvas.clientHeight) return;
    if (rig) { if (rig.update(dt / 1000)) loop.invalidate(); camera = rig.camera; }
    if (camera instanceof PerspectiveCamera) { camera.aspect = canvas.clientWidth / canvas.clientHeight; camera.updateProjectionMatrix(); }
    if (sizedBy !== adapter || sizedW !== canvas.clientWidth || sizedH !== canvas.clientHeight) {
      adapter.setSize(canvas.clientWidth, canvas.clientHeight);
      rig?.resize(canvas.clientWidth, canvas.clientHeight);
      labels.resize(canvas.clientWidth, canvas.clientHeight);
      sizedBy = adapter; sizedW = canvas.clientWidth; sizedH = canvas.clientHeight;
    }
    ensurePost();
    if (post) {
      try { post.render(); }
      catch (error) { console.error("post-processing failed; drawing without it", error); dropPost(); postModule = null; canvas.dataset.post = "failed"; adapter.renderer.setRenderTarget(null); adapter.render(scene, camera); }
    } else adapter.render(scene, camera);
    labels.render(scene, camera);
    canvas.dataset.frames = String(++drawn);
    canvas.dataset.cameraPose = camera.position.toArray().map((n) => n.toFixed(2)).join(",");
    if (!postRequested) {
      postRequested = true;
      void import("../render/post").then((m) => { if (!disposed) { postModule = m; loop.invalidate(); } })
        .catch((error) => { console.error("post-processing is unavailable", error); canvas.dataset.post = "failed"; });
    }
  };
  const loop = createLoop(drawFrame);

  // Releasing this view's context fires webglcontextlost on the old canvas after a newer view may
  // already be mounted in the same container. A disposed view must not raise the banner: the
  // listener comes off in dispose, and a late event is ignored.
  const failure = document.createElement("p");
  failure.className = "webgl-failure";
  failure.setAttribute("role", "alert");
  failure.textContent = copy.viewportLost;
  const recovery = createRecovery<RenderAdapter>({
    backend: () => adapter.backend,
    // The canvas already holds a WebGL 2 context, so a WebGL view must stay on WebGL.
    create: (choice) => createRenderer(canvas, { choice, clearColor: SKY }),
    adopt: (fresh) => {
      const stale = adapter;
      adapter = fresh;
      canvas.dataset.backend = fresh.backend;
      if (sunOk) fresh.renderer.shadowMap.enabled = true; // a recovered renderer keeps its shadows
      watch(fresh);
      dropPost(); // the pipeline belongs to the renderer that is gone; the next frame builds a new one
      void stale.dispose({ releaseContext: false });
      lost = false;
      failure.remove();
      failure.textContent = copy.viewportLost;
      loop.invalidate();
    },
    onGiveUp: (error) => {
      console.error("3D renderer could not be recreated", error);
      failure.textContent = copy.viewportGaveUp;
      container.append(failure);
    },
    isDisposed: () => disposed,
    wait: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  });
  const watch = (a: RenderAdapter): void => a.onLost(() => {
    if (disposed || a !== adapter) return;
    lost = true;
    container.append(failure);
    // WebGPU never fires webglcontextrestored and WebGPURenderer never clears its lost flag, so a
    // lost device is replaced now. WebGL 2 waits for webglcontextrestored.
    if (a.backend === "webgpu") void recovery.recover();
  });
  watch(adapter);
  const onContextRestored = (): void => void recovery.recover();
  canvas.addEventListener("webglcontextrestored", onContextRestored);

  const setSun = (isoDate: string, minutes: number): SunDirection | null => {
    if (!place) return null;
    const direction = sunDirection(localToUtc(isoDate, Math.floor(minutes / 60), minutes % 60), place.latitude, place.longitude);
    canvas.dataset.sunAltitude = direction.altitudeDeg.toFixed(1);
    const up = direction.altitudeDeg > 0;
    sunLight.intensity = up ? SUN_INTENSITY : 0; // intensity, not `visible`: a changed light count recompiles every material
    if (up) aimLight(sunLight, parcel, toThreeDirection(direction), TIERS[tier].shadowMap);
    loop.invalidate();
    return direction;
  };
  setSun(DEFAULT_SUN.isoDate, DEFAULT_SUN.minutes);

  // The picking mirror (three-mesh-bvh) is its own lazy chunk; the ground is only handed out once it exists.
  const { groundMirrorFor, pickGround } = await import("../interact/raycast.ts");
  const pick = createPicker({
    mirror: groundMirrorFor(terrain), pickGround, world, origin: pack.origin, camera: () => camera,
    rect: () => canvas.getBoundingClientRect(),
  });
  canvas.dataset.ground = "ready";

  const groundAt = (x: number, z: number): number => relativeHeightAt(terrain, x, -z);
  const rigReady = import("../interact/rig.ts").then((m) => {
    if (disposed) return;
    rig = new m.CameraRig({ canvas, box, groundAt, onChange: () => loop.invalidate() });
    camera = rig.camera;
    canvas.dataset.cameraRig = "ready";
    loop.invalidate();
  }).catch((error) => { console.error("camera controls are unavailable", error); canvas.dataset.cameraRig = "failed"; });

  const observer = new ResizeObserver(() => loop.invalidate());
  observer.observe(container);
  loop.invalidate();

  const ground: Ground = {
    terrain, gpuTerrain, origin: pack.origin, sigmaV: groundSigma(pack),
    get renderer() { return adapter.renderer; },
    get camera() { return camera; },
    pick, setSun,
  };
  return {
    canvas, ground, tier, rigReady,
    host: {
      root: layers,
      invalidate: () => loop.invalidate(),
      setCameraEnabled: (on) => { if (rig) rig.enabled = on; },
    },
    setLayers: (verbs) => { canvas.dataset.layers = [...verbs].sort().join(","); },
    setPostLook(next) {
      if (look === next) return;
      look = next;
      loop.invalidate();
    },
    async dispose() {
      disposed = true;
      canvas.removeEventListener("webglcontextrestored", onContextRestored);
      failure.remove();
      labels.dispose();
      observer.disconnect();
      loop.dispose();
      dropPost();
      rig?.dispose();
      gpuTerrain.dispose();
      await adapter.dispose({ releaseContext: true });
      canvas.remove();
    },
  };
}
