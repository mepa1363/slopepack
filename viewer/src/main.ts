import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { loadAll, type Pack, type Terrain } from "./pack";
import { elevationAt, formatHeight, profile, readingAt, relativeHeightAt } from "./probe";
import { buildScene } from "./scene";

type Tab = "3d" | "plan" | "section" | "data";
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

async function main(): Promise<void> {
  const { pack, terrain } = await loadAll();
  const built = buildScene(pack, terrain);
  $("title").textContent = pack.site.address ?? pack.site.name;
  document.title = `slopepack: ${pack.site.address ?? pack.site.name}`;

  const canvas = $<HTMLCanvasElement>("gl");
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setClearColor(0xeeede6);

  const persp = new THREE.PerspectiveCamera(45, 1, 0.1, 5000);
  const dir = new THREE.Vector3(-0.7, 0.9, 1.1).normalize();
  persp.position.copy(built.center).addScaledVector(dir, built.radius * 2.4);
  const ortho = new THREE.OrthographicCamera(-1, 1, 1, -1, -2000, 2000);
  ortho.position.set(built.center.x, 500, built.center.z);
  ortho.up.set(0, 0, -1); // north is up on screen
  ortho.lookAt(built.center.x, 0, built.center.z);

  const orbit = new OrbitControls(persp, canvas);
  orbit.target.copy(built.center);
  const pan = new OrbitControls(ortho, canvas);
  pan.target.set(built.center.x, 0, built.center.z);
  pan.enableRotate = false;
  pan.screenSpacePanning = true;
  pan.enabled = false;

  let tab: Tab = "3d";
  let queued = false;
  let first = true;
  const draw = (): void => {
    queued = false;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (canvas.width !== Math.floor(w * renderer.getPixelRatio()) || canvas.height !== Math.floor(h * renderer.getPixelRatio()))
      renderer.setSize(w, h, false);
    persp.aspect = w / h;
    persp.updateProjectionMatrix();
    const half = built.radius * 1.15;
    const aspect = w / h;
    const zoom = ortho.zoom;
    ortho.left = -half * Math.max(1, aspect);
    ortho.right = half * Math.max(1, aspect);
    ortho.top = half * Math.max(1, 1 / aspect);
    ortho.bottom = -half * Math.max(1, 1 / aspect);
    ortho.zoom = zoom;
    ortho.updateProjectionMatrix();
    renderer.render(built.scene, tab === "plan" ? ortho : persp);
    if (first) {
      first = false;
      performance.mark("first-render");
      api.firstRenderMs = performance.now();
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

  // layer toggles
  const layerBox = $("layers");
  const defs: [string, string, boolean, THREE.Object3D][] = [
    ["terrain", "Terrain (slope)", true, built.groups.terrain],
    ["contours", "Contours", true, built.groups.contours],
    ["flow", "Flow", true, built.groups.flow],
    ["outlines", "Parcel and house", true, built.groups.outlines],
    ["spots", "Spot heights", true, built.groups.spots],
  ];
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

  // click for elevation
  const probe = $("probe");
  const ray = new THREE.Raycaster();
  let down: [number, number] | null = null;
  canvas.addEventListener("pointerdown", (e) => (down = [e.clientX, e.clientY]));
  canvas.addEventListener("pointerup", (e) => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
    const r = canvas.getBoundingClientRect();
    const ndc = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -(((e.clientY - r.top) / r.height) * 2 - 1));
    ray.setFromCamera(ndc, tab === "plan" ? ortho : persp);
    const hit = ray.intersectObject(built.terrain)[0];
    if (hit) showReading(hit.point.x, -hit.point.z);
  });

  const showReading = (x: number, y: number): boolean => {
    const rd = readingAt(pack, terrain, x, y);
    if (!rd) return false;
    const rel = rd.h - pack.origin.h;
    built.marker.position.set(x, rel + 0.2, -y);
    built.marker.visible = true;
    probe.style.display = "block";
    probe.innerHTML =
      `<b>${esc(formatHeight(rd.h, rd.sigma))}</b> <span class="muted">${esc(pack.origin.vdatum)}</span>` +
      `<small>${esc(rd.status)} · ${esc(rd.prov.source)}${rd.prov.project ? ` (${esc(rd.prov.project)})` : ""}, acquired ${esc(rd.prov.acquired)}` +
      `${rd.slopePct !== null ? ` · slope ${rd.slopePct.toFixed(0)} % ± ${(slopeSigma(pack, rd.status)).toFixed(0)}` : ""}</small>`;
    render();
    return true;
  };

  // section tab
  const sec = $("sec");
  const secUi = buildSection(sec, pack, terrain);

  // data tab
  $("data").innerHTML = dataHtml(pack);

  const panels: Record<Tab, HTMLElement | null> = { "3d": null, plan: null, section: sec, data: $("data") };
  const setTab = (next: Tab): void => {
    tab = next;
    for (const b of document.querySelectorAll<HTMLButtonElement>("nav button"))
      b.setAttribute("aria-selected", String(b.dataset.tab === next));
    for (const [k, el] of Object.entries(panels)) el?.classList.toggle("on", k === next);
    const gl = next === "3d" || next === "plan";
    canvas.style.display = gl ? "block" : "none";
    layerBox.style.display = gl ? "flex" : "none";
    probe.style.display = gl && built.marker.visible ? "block" : "none";
    orbit.enabled = next === "3d";
    pan.enabled = next === "plan";
    if (next === "section") secUi.redraw();
    render();
  };
  for (const b of document.querySelectorAll<HTMLButtonElement>("nav button"))
    b.addEventListener("click", () => setTab(b.dataset.tab as Tab));

  const api: SlopepackApi = {
    ready: true,
    firstRenderMs: null,
    elevationAt: (x, y) => elevationAt(pack, terrain, x, y),
    relativeHeightAt: (x, y) => relativeHeightAt(terrain, x, y),
    click: showReading,
    setTab,
    probeText: () => probe.textContent ?? "",
    origin: pack.origin,
    benchmark: (n) => {
      const t0 = performance.now();
      for (let i = 0; i < n; i++) renderer.render(built.scene, tab === "plan" ? ortho : persp);
      renderer.getContext().finish();
      return (performance.now() - t0) / n;
    },
  };
  window.__slopepack = api;
  render();
}

function slopeSigma(pack: Pack, status: "measured" | "inferred"): number {
  return pack.provenance["slope_pct"]?.[status]?.sigma ?? NaN;
}

interface SlopepackApi {
  ready: boolean;
  firstRenderMs: number | null;
  elevationAt: (x: number, y: number) => number;
  relativeHeightAt: (x: number, y: number) => number;
  click: (x: number, y: number) => boolean;
  setTab: (t: Tab) => void;
  probeText: () => string;
  origin: Pack["origin"];
  /** Average milliseconds for one render of the current view (n renders). */
  benchmark: (n: number) => number;
}
declare global {
  interface Window {
    __slopepack?: SlopepackApi;
  }
}

function buildSection(host: HTMLElement, pack: Pack, t: Terrain): { redraw: () => void } {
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
    let lo = Infinity, hi = -Infinity;
    for (const z of t.z) if (Number.isFinite(z)) { lo = Math.min(lo, z); hi = Math.max(hi, z); }
    for (let r = 0; r < t.height; r++)
      for (let q = 0; q < t.width; q++) {
        const i = r * t.width + q;
        if (t.status[i] === 0 || !Number.isFinite(t.z[i]!)) { c.fillStyle = "#0000"; c.clearRect(q * px, r * px, px, px); continue; }
        const k = (t.z[i]! - lo) / Math.max(1e-6, hi - lo);
        c.fillStyle = t.status[i] === 2 ? `hsl(220 8% ${35 + 40 * k}%)` : `hsl(${120 - 100 * k} 45% ${35 + 25 * k}%)`;
        c.fillRect(q * px, r * px, px, px);
      }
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
    if (p.length < 2) { text.textContent = "That line leaves the surveyed area."; return; }
    const len = p[p.length - 1]!.d;
    let lo = Math.min(...p.map((q) => q.h - q.sigma)), hi = Math.max(...p.map((q) => q.h + q.sigma));
    const pad = 0.1 * (hi - lo || 1); lo -= pad; hi += pad;
    const X = (d: number) => 40 + (d / len) * (prof.width - 50);
    const Y = (h: number) => prof.height - 24 - ((h - lo) / (hi - lo)) * (prof.height - 40);
    c.fillStyle = "#2f6f4f33";
    c.beginPath();
    p.forEach((q, i) => (i ? c.lineTo(X(q.d), Y(q.h + q.sigma)) : c.moveTo(X(q.d), Y(q.h + q.sigma))));
    for (let i = p.length - 1; i >= 0; i--) c.lineTo(X(p[i]!.d), Y(p[i]!.h - p[i]!.sigma));
    c.fill();
    c.lineWidth = 2;
    for (let i = 1; i < p.length; i++) {
      c.strokeStyle = p[i]!.status === "inferred" ? "#888" : "#2f6f4f";
      c.setLineDash(p[i]!.status === "inferred" ? [5, 4] : []);
      c.beginPath(); c.moveTo(X(p[i - 1]!.d), Y(p[i - 1]!.h)); c.lineTo(X(p[i]!.d), Y(p[i]!.h)); c.stroke();
    }
    c.setLineDash([]);
    c.fillStyle = "#888"; c.font = "11px system-ui";
    c.fillText(`${hi.toFixed(1)} m`, 2, 12); c.fillText(`${lo.toFixed(1)} m`, 2, prof.height - 26);
    c.fillText("0", 40, prof.height - 8); c.fillText(`${len.toFixed(1)} m`, prof.width - 50, prof.height - 8);
    const rise = p[p.length - 1]!.h - p[0]!.h;
    text.textContent = `Length ${len.toFixed(1)} m, change in height ${rise.toFixed(1)} m (band = ± sigma; dashed = inferred under the house).`;
  };

  map.addEventListener("pointerup", (e) => {
    const r = map.getBoundingClientRect();
    const x = t.x0 + ((e.clientX - r.left) / r.width * map.width / px - 0.5) * t.cell;
    const y = t.y0 - ((e.clientY - r.top) / r.height * map.height / px - 0.5) * t.cell;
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
