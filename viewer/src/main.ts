import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import {
  loadAll,
  type DrainageCheck,
  type OptionCheck,
  type Pack,
  type Quantity,
  type Terrain,
  type WallCheck,
} from "./pack";
import { elevationAt, formatHeight, formatValue, profile, quantityText, readingAt, relativeHeightAt } from "./probe";
import { buildOptionGroups, buildScene, toThree } from "./scene";
import { cutAt, designHeightAt } from "./options";
import { mountAlignment, type AlignmentPane, type XYZ } from "./alignment";
import { mountDesignStudies } from "./design-studies";
import { mountScanPlacement } from "./scan-placement";
import { FITTED_SCAN_COLOUR, fittedScanLabel, scanPositions } from "./yard/scene/scan";
import { mountObservations } from "./observations";
import { mountExploration } from "./exploration";
import { buildConceptOverlay, drawingBounds, sampleGround, type View } from "./exploration-geometry";

type Tab = "3d" | "plan" | "section" | "options" | "data" | "alignment" | "explore" | "placement" | "studies";
const $ = <T extends HTMLElement>(id: string): T => {
  const el = document.getElementById(id);
  if (!el) throw new Error(`missing #${id}`);
  return el as T;
};

function showError(msg: string): void {
  const e = $("err");
  e.style.display = "block";
  e.textContent = `Could not open this pack: ${msg}`;
}

function esc(s: string): string {
  return s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c] as string);
}

interface SlopepackApi {
  ready: boolean;
  firstRenderMs: number | null;
  elevationAt: (x: number, y: number) => number;
  relativeHeightAt: (x: number, y: number) => number;
  click: (x: number, y: number) => boolean;
  /** Screen position (CSS px, page coordinates) of a local point on the terrain in the current view. */
  screenOf: (x: number, y: number) => { x: number; y: number };
  setTab: (t: Tab) => void;
  setOption: (o: string | null) => void;
  probe: (x: number, y: number) => boolean;
  designHeightAt: (x: number, y: number) => number;
  optionsTableText: () => string;
  probeText: () => string;
  layerVisible: (id: string) => boolean;
  origin: Pack["origin"];
  alignmentScreenOf?: (pane: AlignmentPane, p: XYZ) => { x: number; y: number };
  /** Screen angle of north, degrees clockwise from straight up, in the current 3D or Plan view. */
  northAngleDeg: () => number;
  /** Average ms per render, forced to complete by reading a pixel back. */
  benchmark: (n: number) => number;
}
declare global {
  interface Window {
    __slopepack?: SlopepackApi;
  }
}

async function main(): Promise<void> {
  const { pack, terrain } = await loadAll();
  const built = buildScene(pack, terrain);
  let option: string | null = null;
  const optionGroups = buildOptionGroups(pack, (o, x, y) => designHeightAt(pack, terrain, o, x, y));
  for (const g of optionGroups.values()) built.scene.add(g);
  $("title").textContent = pack.site.address ?? pack.site.name;
  document.title = `slopepack: ${pack.site.address ?? pack.site.name}`;

  const canvas = $<HTMLCanvasElement>("gl");
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setClearColor(0xeeede6);
  renderer.localClippingEnabled = !!pack.exploration;

  const persp = new THREE.PerspectiveCamera(45, 1, 0.1, 5000);
  const dir = new THREE.Vector3(-0.7, 0.9, 1.1).normalize();
  persp.position.copy(built.center).addScaledVector(dir, built.radius * 2.4);
  const ortho = new THREE.OrthographicCamera(-1, 1, 1, -1, -2000, 2000);
  ortho.position.set(built.center.x, 500, built.center.z);
  ortho.up.set(0, 0, -1); // north is up on screen
  ortho.lookAt(built.center.x, 0, built.center.z);

  const studyPerspective = new THREE.PerspectiveCamera(45, 1, 0.1, 5000);
  const studyOrtho = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 2000);
  studyOrtho.up.set(0, 0, -1);

  let exploreView: View = "terrain";
  const exploration = pack.exploration;
  const concept = exploration && buildConceptOverlay(exploration, terrain, built.terrain);
  const slopeMaterial = built.terrain.material;
  const explorationMaterial = exploration && new THREE.MeshLambertMaterial({
    color: 0x83966e, side: THREE.DoubleSide,
  });
  const exploreOblique = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 5000);
  const explorePlan = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 5000);
  let exploreRadius = 1;
  if (exploration && concept) {
    const corners = drawingBounds(exploration).map(p => toThree(...p, sampleGround(terrain, p) ?? 0));
    const sphere = new THREE.Box3().setFromPoints(corners).getBoundingSphere(new THREE.Sphere());
    exploreRadius = sphere.radius * 1.22;
    explorePlan.up.set(0, 0, -1);
    explorePlan.position.copy(sphere.center).add(new THREE.Vector3(0, 100, 0));
    explorePlan.lookAt(sphere.center);
    exploreOblique.position.copy(sphere.center).add(new THREE.Vector3(35, 42, -52));
    exploreOblique.lookAt(sphere.center);
    concept.group.visible = false;
    built.scene.add(concept.group);
  }

  const orbit = new OrbitControls(persp, canvas);
  orbit.target.copy(built.center);
  const pan = new OrbitControls(ortho, canvas);
  pan.target.set(built.center.x, 0, built.center.z);
  pan.enableRotate = false;
  pan.screenSpacePanning = true;
  pan.enabled = false;

  let tab: Tab = "3d";
  let placementPlan = false;
  let studiesPlan = false;
  let queued = false;
  let contextLost = false;
  const activeCamera = (): THREE.Camera => {
    if (tab === "explore") return exploreView === "plan" ? explorePlan : exploreOblique;
    if (tab === "studies") return studiesPlan ? studyOrtho : studyPerspective;
    return tab === "plan" || (tab === "placement" && placementPlan) ? ortho : persp;
  };

  const api: SlopepackApi = {
    ready: false,
    firstRenderMs: null,
    elevationAt: (x, y) => elevationAt(pack, terrain, x, y),
    relativeHeightAt: (x, y) => relativeHeightAt(terrain, x, y),
    click: (x, y) => showReading(x, y),
    screenOf: (x, y) => {
      const h = relativeHeightAt(terrain, x, y);
      const v = new THREE.Vector3(x, Number.isFinite(h) ? h : 0, -y).project(activeCamera());
      const r = canvas.getBoundingClientRect();
      return { x: r.left + ((v.x + 1) / 2) * r.width, y: r.top + ((1 - v.y) / 2) * r.height };
    },
    setTab: (t) => setTab(t),
    setOption: (o) => setOption(o),
    probe: (x, y) => showReading(x, y),
    designHeightAt: (x, y) => designHeightAt(pack, terrain, option, x, y),
    optionsTableText: () => $("opts").innerText,
    probeText: () => probe.textContent ?? "",
    northAngleDeg: () => northAngle(),
    layerVisible: (id) => defs.find((d) => d[0] === id)?.[3].visible ?? false,
    origin: pack.origin,
    benchmark: (n) => {
      const gl = renderer.getContext();
      const px = new Uint8Array(4);
      const t0 = performance.now();
      for (let i = 0; i < n; i++) renderer.render(built.scene, activeCamera());
      gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); // waits for the GPU to finish
      return (performance.now() - t0) / n;
    },
  };

  const northAngle = (): number => {
    // project a point and the point 10 m north of it, and take the angle of that screen vector
    const cam = activeCamera();
    const a = built.center.clone().project(cam);
    const b = built.center.clone().add(new THREE.Vector3(0, 0, -10)).project(cam);
    // NDC is stretched by the canvas aspect: use true pixel proportions for the angle
    const w = canvas.clientWidth || 1, h = canvas.clientHeight || 1;
    return (Math.atan2((b.x - a.x) * w, (b.y - a.y) * h) * 180) / Math.PI;
  };
  const needle = document.getElementById("needle");
  const updateNorth = (): void => {
    needle?.setAttribute("transform", `rotate(${northAngle().toFixed(1)})`);
  };

  const draw = (): void => {
    queued = false;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (w === 0 || h === 0 || contextLost) return; // hidden tab or lost context: nothing to draw
    const pr = renderer.getPixelRatio();
    if (canvas.width !== Math.floor(w * pr) || canvas.height !== Math.floor(h * pr)) renderer.setSize(w, h, false);
    for (const camera of [persp, studyPerspective]) {
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    }
    const aspect = w / h;
    for (const camera of [ortho, studyOrtho, exploreOblique, explorePlan]) {
      const half = camera === studyOrtho ? 7.4 : camera === ortho ? built.radius * 1.15 : exploreRadius;
      camera.left = -half * Math.max(1, aspect);
      camera.right = -camera.left;
      camera.top = half * Math.max(1, 1 / aspect);
      camera.bottom = -camera.top;
      camera.updateProjectionMatrix();
    }
    renderer.render(built.scene, activeCamera());
    updateNorth();
    if (api.firstRenderMs === null) {
      performance.mark("first-render");
      api.firstRenderMs = performance.now();
      api.ready = true; // only now: tests and users may rely on a frame having been drawn
    }
  };
  const render = (): void => {
    if (!queued) {
      queued = true;
      requestAnimationFrame(draw);
    }
  };
  orbit.addEventListener("change", render);
  pan.addEventListener("change", render);
  new ResizeObserver(render).observe(canvas);
  canvas.addEventListener("webglcontextlost", (e) => {
    e.preventDefault(); // phones drop the context when the app is backgrounded
    contextLost = true;
  });
  canvas.addEventListener("webglcontextrestored", () => {
    contextLost = false;
    render();
  });

  // layer toggles and legend
  const layerBox = $("layers");
  const defs: [string, string, boolean, THREE.Object3D][] = [
    ["terrain", "Terrain (slope)", true, built.groups.terrain],
    ["contours", "Contours", true, built.groups.contours],
    ["flow", "Flow", true, built.groups.flow],
    ["outlines", "Parcel and house", true, built.groups.outlines],
    ["spots", "Spot heights", true, built.groups.spots],
  ];
  if (pack.fitted_scan) {
    const fitted = new THREE.Group();
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(scanPositions(pack.fitted_scan.points), 3));
    fitted.add(new THREE.Points(geometry, new THREE.PointsMaterial({ color: FITTED_SCAN_COLOUR, size: 0.12 })));
    built.scene.add(fitted);
    defs.push(["fitted-scan", fittedScanLabel(pack.fitted_scan), true, fitted]);
  }
  const scanOverlay = new THREE.Group();
  if (pack.alignment_scan) {
    built.scene.add(scanOverlay);
    defs.push(["aligned-scan", "Aligned scan", true, scanOverlay]);
  }
  for (const [id, label, on, obj] of defs) {
    const l = document.createElement("label");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = on;
    cb.id = `layer-${id}`;
    cb.addEventListener("change", () => {
      obj.visible = cb.checked;
      render();
    });
    l.append(cb, label);
    layerBox.append(l);
  }
  const legend = document.createElement("div");
  legend.id = "legend";
  legend.innerHTML = "slope 0 <i></i> 40 %<br><s></s> greyed = inferred (under the house)<br>dashed lines = inferred contours";
  layerBox.append(legend);

  const setOption = (o: string | null): void => {
    option = o;
    for (const [k, g] of optionGroups) g.visible = tab !== "placement" && tab !== "studies" && k === o;
    for (const b of document.querySelectorAll<HTMLButtonElement>("#switch button"))
      b.setAttribute("aria-pressed", String((b.dataset.option ?? "") === (o ?? "")));
    if (tab === "section") secUi.redraw();
    if (lastProbe) showReading(...lastProbe);
    render();
  };
  const present = (pack.options ?? []).map((q) => q.option);
  if (present.length) {
    const sw = document.createElement("div");
    sw.id = "switch";
    for (const key of ["", ...present]) {
      const b = document.createElement("button");
      b.dataset.option = key;
      b.textContent = key === "" ? "Existing" : `Option ${key}`;
      b.setAttribute("aria-pressed", String(key === ""));
      b.addEventListener("click", () => setOption(key === "" ? null : key));
      sw.append(b);
    }
    layerBox.prepend(sw);
  }

  if (document.body.dataset.client) {
    orbit.saveState();
    pan.saveState();
    const layers = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = "Terrain layers";
    layers.append(summary, ...layerBox.querySelectorAll("label"), legend);
    const reset = document.createElement("button");
    reset.type = "button";
    reset.className = "client-reset";
    reset.textContent = "Reset view";
    reset.addEventListener("click", () => {
      orbit.reset();
      pan.reset();
      render();
    });
    layerBox.append(reset, layers);
  }
  const clientOption = document.body.dataset.clientOption;
  if (clientOption && present.some((key) => key === clientOption)) queueMicrotask(() => setOption(clientOption));

  // click for elevation (primary pointer only, so lifting a finger after a pinch is not a pick)
  const probe = $("probe");
  const ray = new THREE.Raycaster();
  let down: [number, number, number] | null = null;
  canvas.addEventListener("pointerdown", (e) => {
    down = e.isPrimary && e.button === 0 ? [e.clientX, e.clientY, e.pointerId] : null;
  });
  canvas.addEventListener("pointermove", (e) => {
    if (down && e.pointerId === down[2] && Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) down = null;
  });
  canvas.addEventListener("pointercancel", () => { down = null; });
  canvas.addEventListener("pointerup", (e) => {
    const start = down;
    down = null;
    if (tab === "explore") return;
    if (!start || e.pointerId !== start[2] || Math.hypot(e.clientX - start[0], e.clientY - start[1]) > 5) return;
    const r = canvas.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) return;
    const ndc = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -(((e.clientY - r.top) / r.height) * 2 - 1));
    ray.setFromCamera(ndc, activeCamera());
    const hit = ray.intersectObject(built.terrain)[0];
    if (tab === "studies" && studies?.pick(ray, hit, studiesPlan)) {
      built.marker.visible = false;
      probe.style.display = "none";
      render();
      return;
    }
    if (hit) showReading(hit.point.x, -hit.point.z);
  });

  let lastProbe: [number, number] | null = null;
  const showReading = (x: number, y: number): boolean => {
    lastProbe = [x, y];
    const rd = readingAt(pack, terrain, x, y);
    if (!rd) return false;
    built.marker.position.set(x, rd.h - pack.origin.h + 0.2, -y);
    built.marker.visible = true;
    probe.style.display = "block";
    const cut = tab === "placement" || tab === "studies" || option === null ? null : cutAt(pack, terrain, option, x, y);
    let design = "";
    if (cut !== null && option !== null) {
      const dh = designHeightAt(pack, terrain, option, x, y);
      const cs = rd.sigma; // the design level is exact, so the existing ground sets the uncertainty
      const verdict =
        Math.abs(cut) < 2 * cs
          ? `cut or fill, cannot tell (${formatValue(cut, cs, "m")})`
          : `${cut > 0 ? "cut" : "fill"} ${formatValue(Math.abs(cut), cs, "m")}`;
      design = ` \u00b7 option ${option}: design ${dh.toFixed(2)} m, ${verdict} (${rd.status})`;
    }
    const coordinates = tab === "placement" || tab === "studies"
      ? `<small>E ${(pack.origin.e + x).toFixed(2)} · N ${(pack.origin.n + y).toFixed(2)}</small>` : "";
    const slope = rd.slope ? ` · slope ${esc(formatValue(rd.slope.pct, rd.slope.sigma, "%"))} (${esc(rd.slope.status)})` : "";
    probe.innerHTML =
      `<b>${esc(formatHeight(rd.h, rd.sigma))}</b> <span class="muted">${esc(pack.origin.vdatum)}</span>` +
      `<small>${esc(rd.status)} · ${esc(rd.prov.source)}${rd.prov.project ? ` (${esc(rd.prov.project)})` : ""}, acquired ${esc(rd.prov.acquired)}${slope}${esc(design)}</small>` + coordinates;
    render();
    return true;
  };

  const sec = $("sec");
  const secUi = buildSection(sec, pack, terrain, () => option);
  $("data").innerHTML = dataHtml(pack);
  mountObservations($("data"), pack, terrain);
  $("opts").innerHTML = optionsHtml(pack);
  const optionsTab = document.querySelector<HTMLButtonElement>('nav button[data-tab="options"]');
  if (optionsTab && present.length) optionsTab.hidden = false;
  const alignmentPanel = $("alignment");
  const alignmentTab = document.querySelector<HTMLButtonElement>('nav button[data-tab="alignment"]');
  let alignment: ReturnType<typeof mountAlignment> | undefined;
  if (alignmentTab && pack.alignment_scan) {
    alignmentTab.hidden = false;
    let points: THREE.Points | undefined;
    alignment = mountAlignment(alignmentPanel, pack, terrain, pack.alignment_scan, aligned => {
      if (points) {
        scanOverlay.remove(points);
        points.geometry.dispose();
        (points.material as THREE.PointsMaterial).dispose();
        points = undefined;
      }
      if (aligned) {
        const positions = new Float32Array(aligned.length * 3);
        aligned.forEach(([x, y, z], i) => positions.set([x, z, -y], i * 3));
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
        points = new THREE.Points(geometry, new THREE.PointsMaterial({
          color: 0xe88137, size: 0.15,
        }));
        scanOverlay.add(points);
      }
      render();
    });
    api.alignmentScreenOf = alignment.screen;
  }

  const placementPanel = $("scan-placement");
  const placementTab = document.querySelector<HTMLButtonElement>('[data-tab="placement"]')!;
  const localHeight = relativeHeightAt(terrain, 0, 0);
  const placement = document.body.hasAttribute("data-scan-workspace")
    ? mountScanPlacement(placementPanel, canvas, built.scene, pack.origin, terrain,
      Number.isFinite(localHeight) ? localHeight : built.center.y, render, plan => {
        placementPlan = plan;
        setTab("placement");
      }, dragging => {
        orbit.enabled = !dragging && tab === "placement" && !placementPlan;
        pan.enabled = !dragging && tab === "placement" && placementPlan;
      })
    : undefined;
  placementTab.hidden = !placement;

  const studiesPanel = $("design-studies");
  const studiesInput = $("design-studies-data").textContent?.trim();
  const studies = studiesInput
    ? mountDesignStudies(studiesPanel, studiesInput, built.scene, terrain, pack.origin, render, plan => {
      studiesPlan = plan;
      setTab("studies");
    })
    : undefined;
  document.querySelector<HTMLButtonElement>('[data-tab="studies"]')!.hidden = !studies;
  const studyGround = studies && new THREE.MeshLambertMaterial({ color: 0x9ca388, side: THREE.DoubleSide });
  let studyOrbit: OrbitControls | undefined;
  let studyPan: OrbitControls | undefined;
  if (studies) {
    const focus = new THREE.Vector3(2.7, -1.7, -15.6);
    studyPerspective.position.copy(focus).add(new THREE.Vector3(12, 11.5, 12));
    studyOrtho.position.copy(focus).add(new THREE.Vector3(0, 500, 0));
    studyOrbit = new OrbitControls(studyPerspective, canvas);
    studyPan = new OrbitControls(studyOrtho, canvas);
    studyPan.enableRotate = false;
    studyPan.mouseButtons.LEFT = THREE.MOUSE.PAN;
    studyPan.touches.ONE = THREE.TOUCH.PAN;
    studyPan.screenSpacePanning = true;
    for (const controls of [studyOrbit, studyPan]) {
      controls.target.copy(focus);
      controls.update();
      controls.enabled = false;
      controls.addEventListener("change", render);
    }
  }

  const panels: Record<Tab, HTMLElement | null> = {
    "3d": null, plan: null, section: sec, options: $("opts"), data: $("data"),
    alignment: alignmentPanel, explore: $("exploration"), placement: placementPanel, studies: studiesPanel,
  };
  const setTab = (next: Tab): void => {
    tab = next;
    for (const b of document.querySelectorAll<HTMLButtonElement>("nav button"))
      b.setAttribute("aria-selected", String(b.dataset.tab === next));
    for (const [k, el] of Object.entries(panels)) el?.classList.toggle("on", k === next);
    const placing = next === "placement";
    const studying = next === "studies";
    const gl = next === "3d" || next === "plan" || placing || studying;
    canvas.parentElement?.classList.toggle("placing", placing || studying);
    placement?.activate(placing, activeCamera());
    const exploring = next === "explore";
    canvas.parentElement?.classList.toggle("exploring", exploring);
    canvas.style.display = gl || (exploring && exploreView !== "section") ? "block" : "none";
    if (concept) concept.group.visible = exploring;
    if (explorationMaterial || studies) {
      built.terrain.material = studying && studyGround ? studyGround : (exploring && explorationMaterial ? explorationMaterial : slopeMaterial);
    }
    if (studies) studies.group.visible = studying;
    for (const [id, , , group] of defs) {
      if (studying) group.visible = id === "terrain" || id === "outlines";
      else if (exploring) group.visible = id === "terrain" || id === "outlines";
      else group.visible = ($<HTMLInputElement>(`layer-${id}`)).checked;
    }
    for (const [key, group] of optionGroups) group.visible = !exploring && !placing && !studying && key === option;
    built.marker.layers.set(exploring ? 1 : 0);
    document.getElementById("switch")?.toggleAttribute("hidden", placing);
    layerBox.style.display = gl && !studying ? "flex" : "none";
    $("north").style.display = gl ? "block" : "none";
    probe.style.display = gl && built.marker.visible ? "block" : "none";
    orbit.enabled = next === "3d" || (placing && !placementPlan);
    pan.enabled = next === "plan" || (placing && placementPlan);
    if (studyOrbit && studyPan) {
      studyOrbit.enabled = studying && !studiesPlan;
      studyPan.enabled = studying && studiesPlan;
    }
    if (next === "section") secUi.redraw();
    if (next === "alignment") alignment?.redraw();
    if (gl && lastProbe && built.marker.visible) showReading(...lastProbe);
    render();
  };
  for (const b of document.querySelectorAll<HTMLButtonElement>("nav button"))
    b.addEventListener("click", () => setTab(b.dataset.tab as Tab));

  if (exploration && concept) {
    mountExploration($("exploration"), {
      pack, terrain, layout: exploration,
      update(idea, depth, view) {
        concept.update(idea, depth);
        exploreView = view;
        if (tab === "explore") {
          canvas.style.display = view === "section" ? "none" : "block";
          render();
        }
      },
    });
    document.querySelector<HTMLButtonElement>('button[data-tab="explore"]')!.hidden = false;
  }
  window.__slopepack = api;
  if (studies) setTab("studies");
  else if (placement) setTab("placement");
  render();
}

function buildSection(host: HTMLElement, pack: Pack, t: Terrain, getOption: () => string | null): { redraw: () => void } {
  host.innerHTML =
    '<p class="muted">Click two points on the map to cut a section.</p><canvas id="secmap"></canvas><canvas id="secprof"></canvas><div id="sectext" class="muted"></div>';
  const map = host.querySelector<HTMLCanvasElement>("#secmap")!;
  const prof = host.querySelector<HTMLCanvasElement>("#secprof")!;
  const text = host.querySelector<HTMLDivElement>("#sectext")!;
  const pts: [number, number][] = [];
  const W = 760;
  const px = Math.max(1, Math.floor(W / t.width));
  map.width = t.width * px;
  map.height = t.height * px;
  prof.width = W;
  prof.height = 260;
  const toMap = (x: number, y: number): [number, number] => [((x - t.x0) / t.cell + 0.5) * px, ((t.y0 - y) / t.cell + 0.5) * px];

  const drawMap = (): void => {
    const c = map.getContext("2d")!;
    c.clearRect(0, 0, map.width, map.height);
    let lo = Infinity, hi = -Infinity;
    for (const z of t.z) if (Number.isFinite(z)) { lo = Math.min(lo, z); hi = Math.max(hi, z); }
    for (let r = 0; r < t.height; r++)
      for (let q = 0; q < t.width; q++) {
        const i = r * t.width + q;
        if (t.status[i] === 0 || !Number.isFinite(t.z[i]!)) continue;
        const k = (t.z[i]! - lo) / Math.max(1e-6, hi - lo);
        c.fillStyle = t.status[i] === 2 ? `hsl(220 8% ${35 + 40 * k}%)` : `hsl(${120 - 100 * k} 45% ${35 + 25 * k}%)`;
        c.fillRect(q * px, r * px, px, px);
      }
    c.fillStyle = "#888"; c.font = "bold 12px system-ui"; c.textAlign = "right";
    c.fillText("N \u2191", map.width - 6, 16); c.textAlign = "start";  // north is the top of this map
    c.strokeStyle = "#1f5fbf";
    for (const poly of pack.layers.parcel.polygons) for (const ring of poly) {
      c.beginPath();
      ring.forEach(([x, y], i) => { const [mx, my] = toMap(x, y); if (i) c.lineTo(mx, my); else c.moveTo(mx, my); });
      c.stroke();
    }
    if (pts.length) {
      c.strokeStyle = "#ff2d55"; c.fillStyle = "#ff2d55"; c.lineWidth = 2;
      pts.forEach((p, i) => { const [mx, my] = toMap(...p); c.beginPath(); c.arc(mx, my, 4, 0, 7); c.fill(); if (i) { const [ax, ay] = toMap(...pts[0]!); c.beginPath(); c.moveTo(ax, ay); c.lineTo(mx, my); c.stroke(); } });
      c.lineWidth = 1;
    }
  };

  const drawProfile = (): void => {
    const c = prof.getContext("2d")!;
    c.clearRect(0, 0, prof.width, prof.height);
    if (pts.length < 2) { text.textContent = ""; return; }
    const p = profile(pack, t, pts[0]!, pts[1]!);
    const valid = p.filter((q) => q.h !== null);
    const len = p[p.length - 1]!.d;
    if (valid.length < 2) { text.textContent = "That line is not on the surveyed area."; return; }
    const hs = valid.map((q) => q.h!), sg = valid.map((q) => q.sigma);
    let lo = Math.min(...hs.map((h, i) => h - sg[i]!)), hi = Math.max(...hs.map((h, i) => h + sg[i]!));
    const opt = getOption();
    const A = pts[0]!, B = pts[1]!;
    const dz = opt === null ? [] : p.map((q) => {
      const f = len > 0 ? q.d / len : 0;
      return designHeightAt(pack, t, opt, A[0] + (B[0] - A[0]) * f, A[1] + (B[1] - A[1]) * f);
    });
    for (const h of dz) if (Number.isFinite(h)) { lo = Math.min(lo, h); hi = Math.max(hi, h); }
    const pad = 0.1 * (hi - lo || 1); lo -= pad; hi += pad;
    const X = (d: number) => 40 + (d / len) * (prof.width - 50);
    const Y = (h: number) => prof.height - 24 - ((h - lo) / (hi - lo)) * (prof.height - 40);
    // draw run by run: a gap in the data breaks the line and the band
    let run: typeof p = [];
    const flush = (): void => {
      if (run.length > 1) {
        c.fillStyle = "#2f6f4f33";
        c.beginPath();
        run.forEach((q, i) => (i ? c.lineTo(X(q.d), Y(q.h! + q.sigma)) : c.moveTo(X(q.d), Y(q.h! + q.sigma))));
        for (let i = run.length - 1; i >= 0; i--) c.lineTo(X(run[i]!.d), Y(run[i]!.h! - run[i]!.sigma));
        c.fill();
        c.lineWidth = 2;
        for (let i = 1; i < run.length; i++) {
          c.strokeStyle = run[i]!.status === "inferred" ? "#888" : "#2f6f4f";
          c.setLineDash(run[i]!.status === "inferred" ? [5, 4] : []);
          c.beginPath(); c.moveTo(X(run[i - 1]!.d), Y(run[i - 1]!.h!)); c.lineTo(X(run[i]!.d), Y(run[i]!.h!)); c.stroke();
        }
        c.setLineDash([]);
      }
      run = [];
    };
    for (const q of p) { if (q.h === null) flush(); else run.push(q); }
    flush();
    if (opt !== null) {
      // design profile: terrace levels over the existing ground, dashed blue
      c.strokeStyle = "#1f5fbf"; c.lineWidth = 2; c.setLineDash([6, 3]);
      c.beginPath();
      let pen = false;
      p.forEach((q, i) => {
        const h = dz[i]!;
        if (!Number.isFinite(h)) { pen = false; return; }
        if (pen) c.lineTo(X(q.d), Y(h)); else c.moveTo(X(q.d), Y(h));
        pen = true;
      });
      c.stroke(); c.setLineDash([]); c.lineWidth = 1;
    }
    c.fillStyle = "#888"; c.font = "11px system-ui";
    c.fillText(`${hi.toFixed(1)} m`, 2, 12); c.fillText(`${lo.toFixed(1)} m`, 2, prof.height - 26);
    c.fillText("0", 40, prof.height - 8); c.fillText(`${len.toFixed(1)} m`, prof.width - 50, prof.height - 8);
    const a = p[0]!, b = p[p.length - 1]!;
    const notes = [`Length ${len.toFixed(1)} m (between the two clicks).`];
    if (a.h === null || b.h === null) notes.push("An end of the line is off the surveyed area, so no height change is given.");
    else notes.push(`Change in height ${formatValue(b.h - a.h, Math.hypot(a.sigma, b.sigma), "m")}.`);
    if (p.some((q) => q.h === null)) notes.push("Gaps are parts of the line with no data.");
    notes.push("Band = ± sigma; grey dashed = inferred (under the house)." + (opt !== null ? ` Blue dashed = option ${opt} design.` : ""));
    text.textContent = notes.join(" ");
  };

  let downAt: [number, number] | null = null;
  map.addEventListener("pointerdown", (e) => { downAt = e.isPrimary ? [e.clientX, e.clientY] : null; });
  map.addEventListener("pointerup", (e) => {
    if (!e.isPrimary || !downAt || Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 5) return;
    const r = map.getBoundingClientRect();
    const x = t.x0 + (((e.clientX - r.left) / r.width) * (map.width / px) - 0.5) * t.cell;
    const y = t.y0 - (((e.clientY - r.top) / r.height) * (map.height / px) - 0.5) * t.cell;
    if (pts.length >= 2) pts.length = 0;
    pts.push([x, y]);
    drawMap(); drawProfile();
  });
  return { redraw: () => { drawMap(); drawProfile(); } };
}

function provRows(pack: Pack): string {
  const rows: string[] = [];
  for (const [layer, classes] of Object.entries(pack.provenance))
    for (const [cls, p] of Object.entries(classes))
      rows.push(
        `<tr><td>${esc(layer)}</td><td>${esc(cls)}</td><td>${esc(p.source)}${p.project ? `<br><span class="muted">${esc(p.project)}</span>` : ""}</td>` +
          `<td>${esc(p.method)}</td><td>${esc(p.status)}</td><td>${esc(p.acquired)}</td>` +
          `<td>${p.sigma_v_m !== null ? `±${p.sigma_v_m.toPrecision(2)} m` : ""}${p.sigma_h_m !== null ? ` h ±${p.sigma_h_m} m` : ""}${p.sigma !== null ? ` (${esc(p.quantity ?? "")} ±${p.sigma.toPrecision(2)})` : ""}</td><td>${esc(p.sigma_from)}</td></tr>`,
      );
  return rows.join("");
}

function qty(q: Quantity | null | undefined): string {
  if (!q || q.value === null) return `<span class="muted">unknown${q?.reason ? ` (${esc(q.reason)})` : ""}</span>`;
  if (document.body.dataset.client) return `${esc(quantityText(q))} <span class="muted">${esc(q.status)}</span>`;
  const dp = q.unit === "count" ? 0 : q.unit === "pct" ? 1 : 2;
  const unit = q.unit === "pct" ? "%" : q.unit === "m2" ? "m\u00b2" : q.unit === "m3" ? "m\u00b3" : q.unit;
  const range = q.low !== null && q.high !== null ? ` <span class="muted">(${q.low.toFixed(dp)} to ${q.high.toFixed(dp)})</span>` : "";
  return `${q.value.toFixed(dp)} ${esc(unit)}${range} <span class="muted">${esc(q.status)}</span>`;
}

function badge(status: string): string {
  return `<span class="badge ${esc(status)}">${esc(status)}</span>`;
}

function optionsHtml(pack: Pack): string {
  const c = pack.checks;
  if (!c || !c.options.length) return "";
  const head = c.options.map((o) => `<th>Option ${esc(o.option)}</th>`).join("");
  const row = (label: string, f: (o: OptionCheck) => string): string =>
    `<tr><td>${esc(label)}</td>${c.options.map((o) => `<td class="num">${f(o)}</td>`).join("")}</tr>`;
  const permit = (w: WallCheck): string =>
    w.permit === true ? '<span class="badge yes">permit review required</span>' : w.permit === false ? '<span class="badge no">below permit screen</span>' : '<span class="badge maybe">permit unknown</span>';
  const walls = (o: OptionCheck): string =>
    o.walls.length
      ? o.walls.map((w) => `${esc(w.id)}: ${qty(w.combined_height_m)} ${permit(w)}`).join("<br>")
      : '<span class="muted">none</span>';
  const drain = (d: DrainageCheck): string =>
    `${badge(d.status)}${d.reason ? `<br><span class="muted">${esc(d.reason)}</span>` : ""}${d.indicative ? `<br><span class="muted">indicative: ${esc(d.indicative)}</span>` : ""}`;
  const rules = Object.entries(c.rules)
    .map(([k, r]) => `<tr><td>${esc(k)}</td><td>${r.value}</td><td>${esc(r.status)}</td><td>${esc(r.source)}</td></tr>`)
    .join("");
  return (
    `<h2>Terrace options</h2><table><tr><th></th>${head}</tr>` +
    row("Cut", (o) => qty(o.cut_m3)) + row("Fill", (o) => qty(o.fill_m3)) +
    row("Changed area", (o) => qty(o.changed_area_m2)) +
    row("of it inferred", (o) => qty(o.inferred_area_m2)) + row("Walls", walls) +
    row("Drainage", (o) => drain(o.drainage)) +
    row("Block courses", (o) => qty(o.takeoff.block_courses)) +
    row("Base gravel", (o) => qty(o.takeoff.base_gravel_m3)) + row("Backfill", (o) => qty(o.takeoff.backfill_m3)) +
    row("Conflicts", (o) => (o.conflicts.length ? o.conflicts.map((k) => `${esc(k.a)} / ${esc(k.b)} (${esc(k.status)})`).join("<br>") : '<span class="muted">none</span>')) +
    `</table>` +
    (c.existing_drainage ? `<p class="note">Existing ground drainage: ${drain(c.existing_drainage)}</p>` : "") +
    `<h2>Rules used</h2><table><tr><th>Rule</th><th>Value</th><th>Status</th><th>Source</th></tr>${rules}</table>` +
    `<h2>Where the check numbers come from</h2><table><tr><th>Key</th><th>Source</th><th>Method</th><th>Status</th><th>Acquired</th></tr>${Object.entries(c.provenance).map(([k, p]) => `<tr><td>${esc(k)}</td><td>${esc(p.source)}</td><td>${esc(p.method)}</td><td>${esc(p.status)}</td><td>${esc(p.acquired)}</td></tr>`).join("")}</table>` +
    (c.not_checked.length ? `<h2>Not checked</h2><ul>${c.not_checked.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : "") +
    `<p class="muted">Volumes are value with low to high range. Unknown means the data cannot support the check.</p>`
  );
}

function dataHtml(pack: Pack): string {
  const o = pack.origin;
  const spots = pack.layers.spots
    .map((s) => `<tr><td>${esc(s.kind)}</td><td>${esc(formatHeight(s.h, s.sigma_v_m))}</td><td>${esc(s.status)}</td></tr>`)
    .join("");
  const dls = pack.site.dls;
  return (
    `<h2>Site</h2><table><tr><td>Address</td><td>${esc(pack.site.address ?? "")}</td></tr>` +
    `<tr><td>Parcel roll</td><td>${esc(pack.site.roll_number ?? "")}</td></tr>` +
    `<tr><td>DLS section</td><td>${esc(dls["legal_location"] ?? `unknown: ${dls["reason"] ?? ""}`)}</td></tr>` +
    `<tr><td>Coordinates</td><td>${esc(o.crs)}, heights ${esc(o.vdatum)}; local origin E ${o.e} N ${o.n} H ${o.h}</td></tr></table>` +
    `<h2>Spot heights</h2><table><tr><th>Kind</th><th>Height</th><th>Status</th></tr>${spots}</table>` +
    `<h2>Where every number comes from</h2><table><tr><th>Layer</th><th>Class</th><th>Source</th><th>Method</th><th>Status</th><th>Acquired</th><th>Sigma</th><th>Sigma is</th></tr>${provRows(pack)}</table>` +
    `<p class="muted">Not a legal survey. Heights under the house are inferred.</p>`
  );
}

main().catch((e: unknown) => showError(e instanceof Error ? e.message : String(e)));
