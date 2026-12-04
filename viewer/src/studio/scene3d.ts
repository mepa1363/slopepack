import * as THREE from "three";
import type { CameraMode, CameraRig } from "../yard/interact/rig";
import type { Post } from "../yard/render/post";
import { measure as measureGround, type HeightBasis } from "../yard/interact/measure.ts";
import { buildMeasureOverlay, createMeasureTool, disposeOverlay, type GroundHit } from "./measure3d.ts";
import type { Pack, Point } from "../pack";
import { designHeightAt } from "../options";
import { formatHeight, relativeHeightAt } from "../probe";
import { buildMassing, type MassingLabel, type MassingLayer } from "../yard/scene/massing.ts";
import {
  buildObjects, CLICK_DRAG_M, headingToward, markSelected, objectCentre, rotatePointsAbout, translatePoints,
  type LocalObject, type ObjectScene,
} from "./objects3d.ts";
import { createInk } from "./drawing.ts";
import { buildOptionGroups, buildScene, toThree } from "../scene";
import type { Site, Slot } from "./types";
import type { Visibility, Layer } from "./spatial";
import { el } from "./ui";
import { FITTED_SCAN_COLOUR, scanPositions } from "../yard/scene/scan.ts";
import { createLoop } from "../yard/render/loop";
import { createRenderer, rendererChoice, type RenderAdapter } from "../yard/render/adapter";
import { createRecovery } from "./recovery";
import { LAPTOP_DPR, PHONE_DPR, TIERS, chooseTier, createDprController } from "../yard/render/tiers";
import { buildGpuTerrain } from "../yard/render/terrain";
import { LOW_SUN_DEG, aimLight, localToUtc, sunDirection, toThreeDirection } from "../yard/render/sun";
import { utm11nToLatLon } from "../yard/render/utm";
import { createTimeBar } from "../yard/hud/timebar";
import { createLookToggle } from "../yard/hud/look-toggle";
import { createLook } from "../yard/render/look";
import { stylizedOutline, type Look } from "../yard/render/post-plan";
import { textureRes } from "../yard/render/materials/registry";
import { createWorld, setExaggeration, toDataRay } from "../yard/render/exaggeration";
import { EXAGGERATIONS } from "../yard/scene/section";
import * as copy from "../yard/hud/copy";
import type { GroundMirror, pickGround as PickGround } from "../yard/interact/raycast";
import { castsShadow, upgradeLegacy } from "../yard/render/legacy";
import { Sprite } from "three/webgpu";

const SCENE_BACKGROUND = 0xe7ebe3;

// The exaggeration choice survives a scene rebuild (layer toggles, placing objects), like the camera.
let rememberedExaggeration = 1;
let rememberedCamera: CameraMode = "orbit";
let rememberedLook: Look = "stylized";

export async function renderScene(
  container: HTMLElement, site: Site, pack: Pack, slot: Slot | null, visibility: Visibility,
  marker: Point | undefined, onPick: (point: Point) => void, savedCamera?: number[],
  onCamera?: (camera: number[]) => void, objectScene?: ObjectScene,
): Promise<{ fit: () => void; dispose: () => void; north: () => void; exaggeration: () => number; setExaggeration: (factor: number) => void }> {
  const canvas = el("canvas", "three-map");
  canvas.setAttribute("aria-label", "Interactive 3D terrain. Use Plan for numeric and pointer editing.");
  container.append(canvas);
  // stats-gl and the Inspector load only in a development build with ?debug=perf; the DEV guard
  // lets the bundler drop the import (and both libraries) from production.
  const wantPerf = import.meta.env.DEV && new URLSearchParams(location.search).get("debug") === "perf";
  const perfModule = wantPerf ? await import("../yard/debug/perf") : null;
  const rendererOptions = { choice: rendererChoice(location.search), clearColor: SCENE_BACKGROUND,
    inspector: perfModule?.createInspector() };
  const built = buildScene(pack, site.terrain);
  const groups = buildOptionGroups(pack, (o, x, y) => designHeightAt(pack, site.terrain, o, x, y));
  for (const [key, group] of groups) {
    group.visible = key === slot;
    built.scene.add(group);
    for (const wall of pack.options?.find(o => o.option === key)?.walls ?? []) {
      if (wall.samples.length) continue;
      const positions: THREE.Vector3[] = [];
      for (let i = 1; i < wall.coords.length; i++) {
        const a = wall.coords[i - 1], b = wall.coords[i];
        const intervals = Math.min(1000, Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]))));
        for (let j = 0; j < intervals; j++) {
          const points = [j / intervals, (j + 1) / intervals].map(t => {
            const e = a[0] + (b[0] - a[0]) * t, n = a[1] + (b[1] - a[1]) * t;
            return toThree(e, n, relativeHeightAt(site.terrain, e, n) + 0.14);
          });
          if (points.every(p => Number.isFinite(p.y))) positions.push(...points);
        }
      }
      group.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(positions),
        new THREE.LineBasicMaterial({ color: 0x553e2f })));
    }
  }
  for (const [key, group] of Object.entries(built.groups)) {
    if (key === "outlines") {
      group.children[0].visible = visibility.parcel;
      group.children[1].visible = visibility.buildings;
    } else group.visible = visibility[key as Layer];
  }
  // House, trees and fences from the pack's structures section (empty or absent: nothing is added).
  const labelLayer = el("div", "massing-labels");
  const noteList = el("ul", "massing-notes");
  noteList.hidden = true;
  const massingLabels: { label: MassingLabel; node: HTMLElement }[] = [];
  if (pack.structures) {
    const massing = buildMassing(pack.structures, pack.layers.footprints,
      (x, y) => relativeHeightAt(site.terrain, x, y), formatHeight, { showOutsideTrees: visibility.neighbourTrees });
    const shown: Record<MassingLayer, boolean> = { house: visibility.house, trees: visibility.trees, fences: visibility.fences };
    for (const layer of ["house", "trees", "fences"] as MassingLayer[]) {
      massing[layer].visible = shown[layer];
      built.scene.add(massing[layer]);
    }
    if (massing.notes.length) {
      // What could not be drawn, in words, so a missing item is never silent.
      noteList.append(...massing.notes.map(text => el("li", "", text)));
      noteList.hidden = false;
    }
    for (const label of massing.labels) {
      if (!shown[label.layer as MassingLayer]) continue;
      const node = el("span", `massing-label ${label.tone}`, label.text);
      labelLayer.append(node);
      massingLabels.push({ label, node });
    }
  }
  // M8-01: the scan placed by the 4-parameter fit, drawn as points. It never feeds the design.
  if (pack.fitted_scan && visibility.scan) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(scanPositions(pack.fitted_scan.points), 3));
    const fitted = new THREE.Group();
    fitted.name = "fitted-scan";
    fitted.add(new THREE.Points(geometry, new THREE.PointsMaterial({ color: FITTED_SCAN_COLOUR, size: 3, sizeAttenuation: false })));
    built.scene.add(fitted);
  }
  const groundAt = (x: number, y: number) => relativeHeightAt(site.terrain, x, y);
  const placed = objectScene
    ? buildObjects(objectScene.objects, groundAt, { selected: objectScene.selected, floors: objectScene.floors })
    : null;
  if (placed) {
    built.scene.add(placed.group);
    for (const label of placed.labels) {
      const node = el("span", `massing-label ${label.tone}`, label.text);
      labelLayer.append(node);
      massingLabels.push({ label, node });
    }
  }
  upgradeLegacy(built.scene);
  // Created last, so an error while building the scene cannot leak a GPU context.
  let adapter: RenderAdapter = await createRenderer(canvas, rendererOptions);
  canvas.dataset.backend = adapter.backend;
  const phone = matchMedia("(pointer: coarse)").matches && Math.min(innerWidth, innerHeight) < 600;
  const tier = chooseTier({ backend: adapter.backend, deviceMemory: (navigator as { deviceMemory?: number }).deviceMemory,
    microBenchMs: undefined, phone });
  // M2-01: the terrain is a height-texture grid (capped by tier); the old CPU-displaced mesh only
  // supplied the scene's centre and radius.
  const gpuTerrain = buildGpuTerrain(site.terrain, TIERS[tier].terrainCells);
  gpuTerrain.mesh.visible = built.groups.terrain.visible;
  built.scene.remove(built.terrain);
  built.terrain.geometry.dispose();
  (built.terrain.material as THREE.Material).dispose();
  built.terrain = built.groups.terrain = gpuTerrain.mesh;
  built.scene.add(gpuTerrain.mesh);
  // Everything drawn lives under `world`, whose up axis the exaggeration control scales (UI guide §3.4).
  // Lights stay outside it, so the sun keeps its true direction. Data, picks and numbers never see the factor.
  const world = createWorld();
  for (const child of [...built.scene.children]) if (!(child instanceof THREE.Light)) world.add(child);
  built.scene.add(world);
  // Picking uses a CPU mirror with a BVH, in its own lazy chunk (three-mesh-bvh). Until it arrives
  // (about one frame) a pointer finds no ground, which every caller already treats as a miss.
  let disposed = false;
  const measureButton = el("button", "measure-toggle", copy.measureTool) as HTMLButtonElement;
  measureButton.type = "button";
  measureButton.setAttribute("aria-pressed", "false");
  measureButton.disabled = true;
  let mirror: { ground: GroundMirror; pick: typeof PickGround } | null = null;
  void import("../yard/interact/raycast").then(m => {
    if (disposed) return;
    mirror = { ground: m.groundMirrorFor(site.terrain), pick: m.pickGround }; // cached per terrain
    canvas.dataset.ground = "ready";
    measureButton.disabled = cameraMode === "walk";
  }).catch(error => {
    // Without the mirror no pointer finds the ground: say so, never fail silently.
    console.error("ground picking is unavailable", error);
    canvas.dataset.ground = "failed";
  });
  // M2-05: the sun for the lot's own latitude and longitude, from the pack origin (EPSG:2955), with one
  // shadow map fitted to the parcel. Another coordinate system means no sun, said in words, never a guess.
  const sunLight = built.scene.children.find((c): c is THREE.DirectionalLight => c instanceof THREE.DirectionalLight);
  const SUN_INTENSITY = sunLight?.intensity ?? 1.4;
  const sunOk = pack.origin.crs === "EPSG:2955" && sunLight !== undefined;
  let timeBar: ReturnType<typeof createTimeBar> | null = null;
  let applyInitialSun: () => void = () => {};
  let refitSun: () => void = () => {};
  if (sunOk) {
    const place = utm11nToLatLon(pack.origin.e, pack.origin.n);
    // The scan may reach past the parcel; it must not widen the shadow box.
    const fittedScan = built.scene.getObjectByName("fitted-scan");
    if (fittedScan) built.scene.remove(fittedScan);
    const parcel = new THREE.Box3().setFromObject(built.scene);
    if (fittedScan) built.scene.add(fittedScan);
    parcel.expandByVector(new THREE.Vector3(0, 8, 0)); // room for things that stand on the ground
    adapter.renderer.shadowMap.enabled = true;
    gpuTerrain.mesh.receiveShadow = true;
    let casters = 0;
    // Solid lit things cast shadows (house, objects); translucent overlays, handles and markers do not.
    built.scene.traverse(o => {
      if (!(o instanceof THREE.Mesh) || o === gpuTerrain.mesh) return;
      const m = o.material as THREE.Material;
      const solid = castsShadow(m);
      o.castShadow = solid;
      o.receiveShadow = solid;
      if (solid) casters++;
    });
    canvas.dataset.shadowCasters = String(casters);
    const setSun = (isoDate: string, minutes: number) => {
      const when = localToUtc(isoDate, Math.floor(minutes / 60), minutes % 60);
      const direction = sunDirection(when, place.latitude, place.longitude);
      canvas.dataset.sunAltitude = direction.altitudeDeg.toFixed(1);
      // Intensity, not `visible`: a changed light count recompiles every material (a hitch on phones).
      const up = direction.altitudeDeg > 0;
      sunLight!.intensity = up ? SUN_INTENSITY : 0;
      if (up) aimLight(sunLight!, parcel, toThreeDirection(direction), TIERS[tier].shadowMap);
      timeBar?.setNote(!up ? copy.sunBelowHorizon : direction.altitudeDeg < LOW_SUN_DEG ? copy.sunLow : "");
      render();
    };
    timeBar = createTimeBar(setSun);
    container.append(timeBar.element);
    refitSun = () => { // the shadow frustum must hold the drawn (exaggerated) parcel
      parcel.setFromObject(built.scene);
      parcel.expandByVector(new THREE.Vector3(0, 8, 0));
      const v = timeBar!.value();
      setSun(v.isoDate, v.minutes);
    };
    const first = timeBar.value();
    applyInitialSun = () => setSun(first.isoDate, first.minutes); // after `render` exists
  } else {
    container.append(el("p", "time-bar-note", copy.timeBarNoSun));
  }
  // M9-02: the Stylized <-> Realistic toggle. State lives in render/look.ts; the realistic code (KTX2 loader, sky) is
  // imported only when the box is ticked. The choice survives a scene rebuild, as the time bar's does, and
  // kinded meshes added later are swapped on the next frame. Lambert meshes with no kind stay as they were built.
  const res = textureRes({ phone, tier });
  const look = createLook({
    scene: built.scene,
    invalidate: () => loop.invalidate(),
    loadMaterials: async () => {
      const kinds = new Set<string>();
      built.scene.traverse(o => { if (typeof o.userData.kind === "string") kinds.add(o.userData.kind); });
      const { createRealisticMaterials } = await import("../yard/render/materials/realistic");
      const materials = createRealisticMaterials(adapter.renderer, res);
      await materials.load(kinds);
      return materials;
    },
    loadSky: async () => (await import("../yard/render/sky")).loadSky(adapter.renderer, res),
  });
  let postLook: Look = "stylized";
  let applyLook: (next: Look) => Promise<void> = async () => {};
  const lookToggle = createLookToggle(next => applyLook(next), rememberedLook);
  container.append(lookToggle.element);
  // M2-11b: "Make slopes easier to see" (1x, 1.5x, 2x). True scale is the default; the tag says when it is not.
  let exaggeration = 1;
  canvas.dataset.exaggeration = "1";
  const heightsTagEl = el("span", "heights-tag");
  heightsTagEl.hidden = true;
  heightsTagEl.setAttribute("role", "status");
  const exaggerationSelect = el("select", "exaggeration-select") as HTMLSelectElement;
  exaggerationSelect.setAttribute("aria-label", copy.exaggerationLabel);
  for (const f of EXAGGERATIONS) { const o = el("option", "", `${f}×`) as HTMLOptionElement; o.value = String(f); exaggerationSelect.append(o); }
  const exaggerationBox = el("label", "exaggeration-control");
  exaggerationBox.append(copy.exaggerationLabel + " ", exaggerationSelect);
  container.append(exaggerationBox, heightsTagEl);
  const setExaggerationFactor = (factor: number) => {
    const before = exaggeration;
    exaggeration = factor;
    rememberedExaggeration = factor; // survives a scene rebuild, as the time bar's choice does
    setExaggeration(world, factor);
    exaggerationSelect.value = String(factor);
    const tag = copy.heightsTag(factor);
    heightsTagEl.hidden = tag === null;
    heightsTagEl.textContent = tag ?? "";
    canvas.dataset.exaggeration = String(factor);
    refitSun();
    // Keep the user's framing: only heights change, so scale the camera's and the target's height.
    const k = factor / before;
    if (k !== 1) {
      if (rig && cameraMode === "orbit") { const q = rig.pose(); q[1]! *= k; q[4]! *= k; void rig.setPose(q); }
      else if (rig && cameraMode === "walk") void rig.reground().then(() => { camera = rig!.camera; writeEye(); render(); });
      else if (!rig) { camera.position.y *= k; manual.target.y *= k; }
    }
    render();
  };
  exaggerationSelect.addEventListener("change", () => setExaggerationFactor(Number(exaggerationSelect.value)));
  const dprRange = phone ? PHONE_DPR : LAPTOP_DPR;
  // Never above the display's own ratio: more is supersampling nobody asked for.
  const dprMax = Math.max(dprRange.min, Math.min(devicePixelRatio, dprRange.max));
  const dprControl = createDprController({ ...dprRange, max: dprMax, start: dprMax });
  const showStats = new URLSearchParams(location.search).get("debug") === "perf";
  const stats = showStats ? el("div", "tier-overlay") : null;
  if (stats) { stats.setAttribute("aria-hidden", "true"); container.append(stats); }
  const perf = perfModule ? await perfModule.attachStats(container, adapter.renderer) : null;
  const describe = () => {
    canvas.dataset.tier = tier;
    canvas.dataset.look = look.current;
    canvas.dataset.dpr = String(dprControl.dpr);
    if (stats) stats.textContent = `tier ${tier} · dpr ${dprControl.dpr} · ${adapter.backend}`;
  };
  container.append(labelLayer, noteList);
  // The camera is a plain perspective camera until the rig (camera-controls, a lazy chunk, ADR 0029 D16)
  // arrives about one frame later and takes over; then `camera` is whichever the mode needs.
  let camera: THREE.PerspectiveCamera | THREE.OrthographicCamera = new THREE.PerspectiveCamera(42, 1, 0.1, 5000);
  const manual = { target: new THREE.Vector3(), enabled: true };
  let rig: CameraRig | null = null;
  let cameraMode: CameraMode = "orbit";
  canvas.dataset.camera = "orbit";
  const setControlsEnabled = (on: boolean) => { manual.enabled = on; if (rig) rig.enabled = on; };
  const compass = el("div", "north-indicator", "↑ N");
  container.append(compass);
  // The post pipeline (GTAO, ink outline: a lazy chunk) arrives after the first frame and is rebuilt when the
  // renderer, the camera or the pixel ratio changes. Until then, and if it cannot load, the scene draws plain.
  let postModule: typeof import("../yard/render/post") | null = null;
  let post: Post | null = null;
  let postKey: { adapter: RenderAdapter; camera: THREE.Camera; step: number; look: Look } | null = null;
  let postBuilds = 0, postRequested = false, adapterGeneration = 0;
  const dropPost = () => { post?.dispose(); post = null; postKey = null; };
  const failPost = (error: unknown) => {
    console.error("post-processing is unavailable; drawing without it", error);
    dropPost();
    postModule = null;
    canvas.dataset.post = "failed";
  };
  const ensurePost = () => {
    if (!postModule) return;
    // Wait for the camera rig (or its failure) so the pipeline is not built for the throwaway pre-rig camera.
    if (!canvas.dataset.cameraRig) return;
    const dpr = dprControl.dpr, step = Math.max(1, Math.round(dpr)); // the ink step is the DPR rounded: a finer DPR step must not rebuild
    if (postKey && postKey.adapter === adapter && postKey.camera === camera && postKey.step === step && postKey.look === postLook) return;
    dropPost();
    const ink = stylizedOutline(postLook);
    try {
      post = postModule.createPost(adapter.renderer, built.scene, camera, tier, { ink, look: postLook, dpr });
    } catch (error) { failPost(error); return; }
    postKey = { adapter, camera, step, look: postLook };
    canvas.dataset.post = post.nodes.includes("gtao") ? (ink ? "gtao+outline" : "gtao") : (ink ? "outline" : "scene");
    canvas.dataset.postCamera = camera.type;
    canvas.dataset.postBuilds = String(++postBuilds);
    if (postLook === "realistic") {
      const builtPost = post;
      // TRAA, and SSR on the high tier, from the lazy post chunk. Not part of the first frame.
      void builtPost.enableRealistic().then(() => { if (post === builtPost) loop.settle(builtPost.settleFrames()); });
    }
  };
  let lost = false, drawn = 0, sizedW = 0, sizedH = 0, sizedBy: RenderAdapter | null = null;
  let ratioBy: RenderAdapter | null = null, ratioApplied = 0;
  const drawFrame = (_now: number, dt: number) => {
    if (disposed || lost) return;
    if (dt > 0) dprControl.push(dt);
    // setPixelRatio resizes the targets itself, so no separate size pass is needed for it.
    if (ratioBy !== adapter || ratioApplied !== dprControl.dpr) {
      adapter.setPixelRatio(dprControl.dpr);
      ratioBy = adapter; ratioApplied = dprControl.dpr;
    }
    describe();
    if (!canvas.clientWidth || !canvas.clientHeight) return;
    if (rig) {
      if (rig.update(dt / 1000)) render(); // still settling: another frame
      camera = rig.camera;
      if (cameraMode === "walk" && canvas.dataset.cameraSettled === "true") writeEye(); // the eye follows re-drawn ground
    }
    if (camera instanceof THREE.PerspectiveCamera) {
      camera.aspect = canvas.clientWidth / canvas.clientHeight;
      camera.updateProjectionMatrix();
    }
    // Resizing rebuilds the GPU targets, so only when the size or the adapter changed.
    if (sizedBy !== adapter || sizedW !== canvas.clientWidth || sizedH !== canvas.clientHeight) {
      adapter.setSize(canvas.clientWidth, canvas.clientHeight);
      rig?.resize(canvas.clientWidth, canvas.clientHeight);
      sizedBy = adapter; sizedW = canvas.clientWidth; sizedH = canvas.clientHeight;
    }
    ensurePost();
    if (post) {
      try { post.render(); canvas.dataset.postFrom ??= String(drawn + 1); }
      catch (error) { failPost(error); adapter.renderer.setRenderTarget(null); adapter.render(built.scene, camera); }
    } else adapter.render(built.scene, camera);
    perf?.update();
    canvas.dataset.frames = String(++drawn);
    if (!postRequested) {
      postRequested = true;
      void import("../yard/render/post").then(m => {
        if (disposed) return;
        if (placed) markSelected(placed.group, objectScene?.selected ?? null, m.SELECTION_LAYER);
        postModule = m;
        render();
      }).catch(error => { if (!disposed) failPost(error); });
    }
    canvas.dataset.cameraPose = camera.position.toArray().map(n => n.toFixed(2)).join(",");
    if (cameraMode === "plan" && camera instanceof THREE.OrthographicCamera) {
      // Where the terrain box lands on the canvas, for the Plan framing test.
      canvas.dataset.planCorners = JSON.stringify([[box.minX, box.minZ], [box.maxX, box.minZ], [box.maxX, box.maxZ], [box.minX, box.maxZ]]
        .map(([x, z]) => { const p = new THREE.Vector3(x, 0, z).project(camera); return [(p.x + 1) / 2 * canvas.clientWidth, (1 - p.y) / 2 * canvas.clientHeight]; }));
    }
    const centre = built.center.clone().applyMatrix4(world.matrixWorld);
    const a = centre.clone().project(camera);
    const b = centre.clone().add(new THREE.Vector3(0, 0, -10)).project(camera);
    const angle = Math.atan2((b.x - a.x) * canvas.clientWidth, (b.y - a.y) * canvas.clientHeight);
    compass.style.transform = `rotate(${angle}rad)`;
    for (const { label, node } of massingLabels) {
      const p = label.anchor.clone().applyMatrix4(world.matrixWorld).project(camera);
      const visible = p.z > -1 && p.z < 1;
      node.hidden = !visible;
      if (visible) node.style.transform =
        `translate(${(p.x + 1) / 2 * canvas.clientWidth}px, ${(1 - p.y) / 2 * canvas.clientHeight}px) translate(-50%, -100%)`;
    }
    const m = tool.state;
    if (m.a) {
      const screen = (h: GroundHit) => {
        const p = new THREE.Vector3(h.x, h.h, -h.y).applyMatrix4(world.matrixWorld).project(camera);
        return [(p.x + 1) / 2 * canvas.clientWidth, (1 - p.y) / 2 * canvas.clientHeight];
      };
      const r = m.result;
      canvas.dataset.measure = JSON.stringify({
        a: m.a, b: m.b, aScreen: screen(m.a), bScreen: m.b ? screen(m.b) : null,
        ...(r ?? {}),
      });
      if (readoutAnchor) {
        const p = readoutAnchor.clone().applyMatrix4(world.matrixWorld).project(camera);
        readoutNode.hidden = !(p.z > -1 && p.z < 1);
        readoutNode.style.transform = `translate(${(p.x + 1) / 2 * canvas.clientWidth}px, ${(1 - p.y) / 2 * canvas.clientHeight}px) translate(-50%, -100%)`;
      }
    }
  };
  const loop = createLoop(drawFrame);
  const render = () => {
    if (look.current === "realistic") look.sync(); // meshes added since the switch (a rebuild that did not remount)
    loop.invalidate();
  };
  applyLook = async (next) => {
    await look.set(next);
    rememberedLook = next;
    postLook = next;
    dropPost();
    render();
  };
  if (rememberedLook === "realistic") {
    void applyLook("realistic").catch(() => {
      rememberedLook = "stylized";
      postLook = "stylized";
      const box = lookToggle.element.querySelector("input");
      if (box instanceof HTMLInputElement) box.checked = false;
    });
  }
  applyInitialSun();
  const orbitPose = (north: boolean): number[] => {
    const centre = built.center.clone().applyMatrix4(world.matrixWorld);
    const eye = centre.clone().addScaledVector(new THREE.Vector3(north ? 0 : -0.7, 0.95, 1.15).normalize(), built.radius * 2.92);
    return [...eye.toArray(), ...centre.toArray()];
  };
  const position = (north: boolean) => {
    const pose = orbitPose(north);
    if (rig) { if (cameraMode !== "orbit") switchCamera("orbit", false); void rig.setPose(pose); }
    else { camera.position.set(pose[0]!, pose[1]!, pose[2]!); manual.target.set(pose[3]!, pose[4]!, pose[5]!); camera.lookAt(manual.target); }
    render();
  };
  position(false);
  if (rememberedExaggeration !== 1) setExaggerationFactor(rememberedExaggeration); // drawn before the saved camera returns
  const initialPose = savedCamera?.length === 6 ? savedCamera : orbitPose(false);
  if (!rig) { camera.position.set(initialPose[0]!, initialPose[1]!, initialPose[2]!); manual.target.set(initialPose[3]!, initialPose[4]!, initialPose[5]!); camera.lookAt(manual.target); }
  // Terrain bounds as the camera box (x east, z = -north): the Plan frame and the Walk start.
  const t = site.terrain;
  const box = { minX: t.x0, maxX: t.x0 + (t.width - 1) * t.cell, minZ: -t.y0, maxZ: -(t.y0 - (t.height - 1) * t.cell) };
  canvas.dataset.planBox = JSON.stringify(box);
  const drawnGround = (x: number, z: number): number => relativeHeightAt(site.terrain, x, -z) * exaggeration;
  // Eye above the drawn ground in drawn metres: the walker stands 1.6 above what is on screen.
  function writeEye(): void {
    const g = drawnGround(camera.position.x, camera.position.z);
    canvas.dataset.eyeAboveGround = (camera.position.y - g).toFixed(3);
  }
  let switchId = 0;
  const switchCamera = (mode: CameraMode, animate = true) => {
    if (!rig) return;
    const id = ++switchId; // only the latest switch may report "settled"
    cameraMode = rememberedCamera = mode;
    measureButton.disabled = mode === "walk" || canvas.dataset.ground !== "ready";
    if (mode === "walk") tool.cancel(); // no ground to click in first person
    canvas.dataset.camera = mode;
    canvas.dataset.cameraSettled = "false";
    for (const b of cameraButtons) b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
    void rig.setMode(mode, animate).then(() => {
      if (disposed || id !== switchId) return;
      camera = rig!.camera;
      canvas.dataset.cameraSettled = "true";
      if (mode === "walk") writeEye(); else delete canvas.dataset.eyeAboveGround;
      render();
    });
    render();
  };
  const cameraButtons: HTMLButtonElement[] = [];
  const cameraGroup = el("div", "camera-switch");
  cameraGroup.setAttribute("role", "group");
  cameraGroup.setAttribute("aria-label", copy.cameraSwitchLabel);
  for (const [mode, label] of [["orbit", copy.cameraOrbit], ["plan", copy.cameraPlan], ["walk", copy.cameraWalk]] as const) {
    const b = el("button", "", label) as HTMLButtonElement;
    b.type = "button";
    b.dataset.mode = mode;
    b.disabled = true; // until the rig has loaded: a click before then would be dropped
    b.setAttribute("aria-pressed", String(mode === "orbit"));
    b.addEventListener("click", () => switchCamera(mode));
    cameraButtons.push(b);
    cameraGroup.append(b);
  }
  container.append(cameraGroup);
  void import("../yard/interact/rig").then(m => {
    if (disposed) return;
    rig = new m.CameraRig({ canvas, box, groundAt: drawnGround, onChange: () => {
      render();
      if (rig && cameraMode === "orbit") onCamera?.(rig.pose()); // the rig reports once while it is being built
    } });
    rig.enabled = manual.enabled;
    void rig.setPose(initialPose.slice(0, 6));
    camera = rig.camera;
    canvas.dataset.cameraRig = "ready";
    for (const b of cameraButtons) b.disabled = false;
    if (rememberedCamera !== "orbit") switchCamera(rememberedCamera, false);
    render();
  }).catch(error => { console.error("camera controls are unavailable", error); canvas.dataset.cameraRig = "failed"; cameraGroup.hidden = true; });
  const observer = new ResizeObserver(render);
  observer.observe(container);
  const placeMarker = (p: Point) => {
    const h = relativeHeightAt(site.terrain, ...p);
    if (!Number.isFinite(h)) return;
    built.marker.position.copy(toThree(...p, h + 0.12));
    built.marker.visible = true;
    render();
  };
  if (marker) placeMarker(marker);
  const LOST_TEXT = "3D context was lost. Switch to Plan while it recovers.";
  const GAVE_UP_TEXT = "3D could not be restored. Reload the page, or keep working in Plan.";
  const failure = el("p", "webgl-failure", LOST_TEXT);
  failure.setAttribute("role", "alert");
  // Disposing this scene releases the GL context, which fires webglcontextlost on the old canvas
  // after a newer scene may already be mounted in the same container. A disposed scene must not
  // raise the banner: the listeners come off in dispose, and a late event is ignored.
  const recovery = createRecovery<RenderAdapter>({
    backend: () => adapter.backend,
    // The canvas already holds a WebGL 2 context, so a WebGL scene must stay on WebGL.
    create: choice => createRenderer(canvas, { ...rendererOptions, inspector: undefined, choice }),
    adopt: fresh => {
      const stale = adapter;
      adapter = fresh;
      canvas.dataset.backend = fresh.backend;
      if (sunOk) fresh.renderer.shadowMap.enabled = true; // a recovered renderer keeps its shadows
      watch(fresh);
      void perf?.rebind(fresh.renderer);
      canvas.dataset.postAdapter = String(++adapterGeneration);
      dropPost(); // the pipeline belongs to the renderer that is gone; the next frame builds a new one
      void stale.dispose({ releaseContext: false });
      lost = false;
      failure.remove();
      failure.textContent = LOST_TEXT;
      render();
    },
    onGiveUp: error => {
      console.error("3D renderer could not be recreated", error);
      failure.textContent = GAVE_UP_TEXT;
      container.append(failure);
    },
    isDisposed: () => disposed,
    wait: ms => new Promise(resolve => setTimeout(resolve, ms)),
  });
  const watch = (a: RenderAdapter) => a.onLost(() => {
    if (disposed || a !== adapter) return;
    lost = true;
    container.append(failure);
    // WebGPU never fires webglcontextrestored and WebGPURenderer never clears its lost flag, so a
    // lost device is replaced by a new adapter now. WebGL 2 waits for webglcontextrestored.
    if (a.backend === "webgpu") void recovery.recover();
  });
  watch(adapter);
  const onContextRestored = () => void recovery.recover();
  canvas.addEventListener("webglcontextrestored", onContextRestored);
  // M2-15: two-click measure. The maths and state are first-frame code; the TruthChip readout is the lazy yard-hud chunk.
  const demProv = (basis: HeightBasis) => pack.provenance.dem?.[basis];
  const readoutNode = el("span", "measure-readout");
  readoutNode.hidden = true;
  labelLayer.append(readoutNode);
  let overlay: THREE.Group | null = null, unmountReadout: (() => void) | null = null, readoutAnchor: THREE.Vector3 | null = null;
  const clearReadout = () => { unmountReadout?.(); unmountReadout = null; readoutNode.replaceChildren(); readoutNode.className = "measure-readout"; };
  const tool = createMeasureTool({
    measure: (a, b) => measureGround(site.terrain, a, b, basis => demProv(basis)?.sigma_v_m ?? null),
    onChange: s => {
      if (overlay) { disposeOverlay(overlay); overlay = null; }
      clearReadout();
      readoutAnchor = null;
      measureButton.setAttribute("aria-pressed", String(s.active));
      canvas.dataset.measureTool = s.active ? "on" : "off";
      canvas.style.cursor = s.active || objectScene?.tool || draw?.active ? "crosshair" : "";
      if (s.a) {
        overlay = buildMeasureOverlay(s.a, s.b);
        upgradeLegacy(overlay); // WebGPU cannot draw a sized point: the dots become sprites, as for the rest of the scene
        overlay.traverse(o => { if (o instanceof THREE.Sprite) o.material.depthTest = false; }); // drawn over the ground
        world.add(overlay);
        const mid = s.b ? { x: (s.a.x + s.b.x) / 2, y: (s.a.y + s.b.y) / 2, h: (s.a.h + s.b.h) / 2 } : s.a;
        readoutAnchor = new THREE.Vector3(mid.x, mid.h + 0.3, -mid.y);
      } else delete canvas.dataset.measure;
      if (s.a && !s.b) readoutNode.textContent = copy.measureSecondPoint;
      if (s.result) {
        readoutNode.classList.add(s.result.status === "unknown" ? "unknown" : s.result.basis === "inferred" ? "inferred" : "measured");
        const result = s.result;
        void import("../yard/hud/yard-hud").then(m => {
          if (disposed || tool.state.result !== result) return;
          unmountReadout = m.mountMeasureReadout(readoutNode, result, demProv);
          canvas.dataset.measureHud = "ready";
        }).catch(error => {
          if (disposed || tool.state.result !== result) return;
          console.error("the measurement readout is unavailable", error);
          canvas.dataset.measureHud = "failed";
          readoutNode.textContent = copy.measureReadoutFailed;
        });
      }
      readoutNode.hidden = !s.a;
      render();
    },
  });
  measureButton.addEventListener("click", () => { if (!measureButton.disabled) tool.toggle(); });
  container.append(measureButton);
  let down: Point = [0, 0];
  const rayAt = (e: MouseEvent) => {
    const rect = canvas.getBoundingClientRect();
    const ray = new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2(2 * (e.clientX - rect.left) / rect.width - 1,
      1 - 2 * (e.clientY - rect.top) / rect.height), camera);
    return ray;
  };
  const groundHitAt = (e: MouseEvent): GroundHit | null => {
    const ray = rayAt(e).ray;
    const data = toDataRay(world, ray.origin, ray.direction); // the ground is true; only its drawing is stretched
    return mirror?.pick(mirror.ground, data.origin, data.direction) ?? null;
  };
  const terrainAt = (e: MouseEvent): Point | null => {
    const hit = groundHitAt(e);
    return hit ? [hit.x, hit.y] : null;
  };
  /** The object or rotate handle under the pointer, if any. */
  const objectAt = (e: MouseEvent): { id: string; handle: boolean } | null => {
    if (!placed) return null;
    for (const hit of rayAt(e).intersectObjects(placed.group.children, true)) {
      for (let n: THREE.Object3D | null = hit.object; n; n = n.parent) {
        if (n.userData.handleFor) return { id: n.userData.handleFor as string, handle: true };
        if (n.userData.objectId) return { id: n.userData.objectId as string, handle: false };
      }
    }
    return null;
  };
  const reviewLine = (points: Point[] | null, closed: boolean, color: number) => {
    if (!points || points.length < 2) return;
    const vectors = points.map(([x, y]) => toThree(x, y, (Number.isFinite(groundAt(x, y)) ? groundAt(x, y) : 0) + 0.15));
    const geometry = new THREE.BufferGeometry().setFromPoints(vectors);
    const material = new THREE.LineBasicMaterial({ color, depthTest: false });
    const line = closed ? new THREE.LineLoop(geometry, material) : new THREE.Line(geometry, material);
    line.renderOrder = 10;
    world.add(line);
  };
  const draw = objectScene?.draw;
  if (draw) { reviewLine(draw.raw, false, 0x2f3b45); reviewLine(draw.cleaned, draw.closed, 0xe8590c); }
  const ink = createInk<PointerEvent>(terrainAt);
  const showInk = () => {
    drawGhost(ink.points.length > 1 ? [...ink.points] : [...ink.points, ...ink.points], false, true);
    render();
  };
  type Drag = { mode: "move" | "rotate" | "fence"; object?: LocalObject; start: Point; offset: Point; current: Point };
  let drag: Drag | null = null;
  let suppressClick = false;
  let ghost: THREE.Line | null = null;
  const clearGhost = () => {
    if (ghost) { world.remove(ghost); ghost.geometry.dispose(); (ghost.material as THREE.Material).dispose(); ghost = null; }
  };
  const drawGhost = (points: Point[], closed: boolean, overlay = false) => {
    clearGhost();
    const vectors = points.map(([x, y]) => toThree(x, y, (Number.isFinite(groundAt(x, y)) ? groundAt(x, y) : 0) + 0.2));
    // A sketch stays visible through the terrain's relief (it is a guide, not a surface).
    const material = new THREE.LineBasicMaterial({ color: 0xffcc00, depthTest: !overlay });
    ghost = closed ? new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(vectors), material)
      : new THREE.Line(new THREE.BufferGeometry().setFromPoints(vectors), material);
    ghost.renderOrder = overlay ? 10 : 0;
    world.add(ghost);
  };
  const shape = (object: LocalObject): Point[] => object.ring ?? object.line!;
  const updateGhost = (d: Drag) => {
    if (d.mode === "fence") drawGhost([d.start, d.current], false);
    else if (d.mode === "move") drawGhost(translatePoints(shape(d.object!), d.current[0] - d.offset[0] - objectCentre(d.object!)[0],
      d.current[1] - d.offset[1] - objectCentre(d.object!)[1]), Boolean(d.object!.ring));
    else drawGhost(rotatePointsAbout(shape(d.object!), objectCentre(d.object!), headingToward(objectCentre(d.object!), d.current) - d.object!.heading_deg),
      Boolean(d.object!.ring));
    render();
  };
  const endDrag = () => { drag = null; setControlsEnabled(true); clearGhost(); render(); };
  canvas.addEventListener("pointerdown", e => {
    down = [e.clientX, e.clientY];
    suppressClick = false;
    if (tool.state.active || !objectScene) return; // measuring: a drag must not start an object move or ink stroke
    if (draw?.active) {
      if (!ink.down(e)) return; // a second finger (a pinch) must not restart the stroke
      setControlsEnabled(false);
      canvas.setPointerCapture(e.pointerId);
      showInk();
      return;
    }
    const p = terrainAt(e);
    if (objectScene.tool === "fence" && p) {
      drag = { mode: "fence", start: p, offset: [0, 0], current: p };
    } else if (!objectScene.tool) {
      const hit = objectAt(e);
      const object = hit && objectScene.objects.find(o => o.id === hit.id);
      if (hit && object && p) {
        drag = { mode: hit.handle ? "rotate" : "move", object, start: p, current: p,
          offset: [p[0] - objectCentre(object)[0], p[1] - objectCentre(object)[1]] };
      }
    }
    if (drag) { setControlsEnabled(false); canvas.setPointerCapture(e.pointerId); }
  });
  const endInk = () => { ink.cancel(); setControlsEnabled(true); clearGhost(); render(); };
  canvas.addEventListener("pointermove", e => {
    if (ink.active) { if (e.isPrimary) { ink.move(e); showInk(); } return; }
    if (!drag) return;
    const p = terrainAt(e);
    if (p) { drag.current = p; updateGhost(drag); }
  });
  canvas.addEventListener("pointerup", e => {
    if (ink.active && draw) {
      const done = ink.up(e);
      if (!done) return; // a second finger lifting: the stroke goes on
      suppressClick = true;
      endInk();
      draw.onStroke(done.points, done.misses);
      return;
    }
    if (!drag || !objectScene) return;
    const d = drag;
    const p = terrainAt(e) ?? d.current;
    const moved = Math.hypot(p[0] - d.start[0], p[1] - d.start[1]);
    suppressClick = true;
    endDrag();
    if (d.mode === "fence") objectScene.onPlace(d.start, moved >= CLICK_DRAG_M ? p : null);
    else if (moved < CLICK_DRAG_M) objectScene.onSelect(d.object!.id);
    else if (d.mode === "move") objectScene.onMove(d.object!.id, [p[0] - d.offset[0], p[1] - d.offset[1]]);
    else objectScene.onRotate(d.object!.id, headingToward(objectCentre(d.object!), p));
  });
  canvas.addEventListener("pointercancel", () => {
    if (ink.active) { suppressClick = true; endInk(); }
    if (drag) { suppressClick = true; endDrag(); }
  });
  const escape = (e: KeyboardEvent) => {
    if (e.key === "Escape" && ink.active) endInk();
    if (e.key === "Escape" && drag) endDrag();
    if (e.key === "Escape" && tool.state.active) tool.cancel();
  };
  window.addEventListener("keydown", escape);
  if (objectScene?.tool || draw?.active) canvas.style.cursor = "crosshair";
  canvas.addEventListener("click", e => {
    if (Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4 || suppressClick) return;
    if (tool.state.active) { const hit = groundHitAt(e); if (hit) tool.click(hit); return; }
    const p = terrainAt(e);
    if (!p) return;
    if (objectScene?.tool) { objectScene.onPlace(p, null); return; } // a fence is placed by dragging
    if (objectScene && objectScene.selected !== null && !objectAt(e)) objectScene.onSelect(null);
    placeMarker(p);
    onPick(p);
  });
  return { exaggeration: () => exaggeration, setExaggeration: setExaggerationFactor, fit: () => position(false), north: () => position(true), dispose: () => {
    disposed = true;
    timeBar?.dispose();
    cameraGroup.remove();
    if (overlay) disposeOverlay(overlay);
    clearReadout();
    measureButton.remove();
    lookToggle.dispose();
    look.dispose();
    exaggerationBox.remove();
    heightsTagEl.remove();
    gpuTerrain.dispose(); // the cached ground mirror belongs to the terrain, not to this scene
    window.removeEventListener("keydown", escape);
    clearGhost();
    canvas.removeEventListener("webglcontextrestored", onContextRestored);
    failure.remove();
    stats?.remove();
    perf?.dispose();
    labelLayer.remove();
    noteList.remove();
    compass.remove();
    canvas.remove();
    loop.dispose();
    observer.disconnect();
    rig?.dispose();
    built.scene.traverse(object => {
      if (object instanceof Sprite) { (object.material as THREE.Material).dispose(); return; } // its geometry is shared
      if (!(object instanceof THREE.Mesh || object instanceof THREE.Line || object instanceof THREE.Points)) return;
      object.geometry.dispose();
      for (const material of Array.isArray(object.material) ? object.material : [object.material]) material.dispose();
    });
    dropPost();
    void adapter.dispose();
  } };
}
