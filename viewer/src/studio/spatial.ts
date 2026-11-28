import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { Pack, Point } from "../pack";
import { designHeightAt } from "../options";
import { formatHeight, profile, readingAt, relativeHeightAt } from "../probe";
import { buildOptionGroups, buildScene, toThree } from "../scene";
import type { Feature, Geometry, Site, Slot } from "./types";
import type { DesignIssue, IssueGeometry } from "./types";
import { el, svg } from "./ui";

export type Layer = "terrain" | "contours" | "parcel" | "buildings" | "flow" | "spots";
export const layers: [Layer, string][] = [
  ["terrain", "Terrain"], ["contours", "Contours"], ["parcel", "Parcel boundary"],
  ["buildings", "Building outlines"], ["flow", "Modeled flow"], ["spots", "Spot heights"],
];
export type Visibility = Record<Layer, boolean>;
export const defaultLayers: Visibility = {
  terrain: true, contours: true, parcel: true, buildings: true, flow: false, spots: false,
};

export function rings(geometry: IssueGeometry): Point[][] {
  if (geometry.type === "LineString") return [geometry.coordinates];
  return geometry.type === "MultiPolygon" ? geometry.coordinates.flat() : geometry.coordinates;
}

export const localPoint = (p: Point, origin: Pack["origin"]): Point => [p[0] - origin.e, p[1] - origin.n];
export const projectedPoint = (p: Point, origin: Pack["origin"]): Point => [p[0] + origin.e, p[1] + origin.n];

function pointsPath(points: Point[], closed: boolean): string {
  if (!points.length) return "";
  return points.map(([e, n], i) => `${i ? "L" : "M"} ${e} ${-n}`).join(" ") + (closed ? " Z" : "");
}

function path(polygons: Point[][], cls: string, closed = true): SVGPathElement {
  return svg("path", {
    d: polygons.map(p => pointsPath(p, closed)).join(" "), class: cls,
    "fill-rule": "evenodd", "vector-effect": "non-scaling-stroke",
  });
}

export function candidateMap(parcel: Geometry, buildings: Geometry[]): SVGSVGElement {
  const map = svg("svg", { class: "candidate-map", role: "img", "aria-label": "Parcel and roof outline, north up" });
  const all = rings(parcel);
  const point = all[0]?.[0] ?? [0, 0];
  const local = (g: Geometry) => rings(g).map(r => r.map(([e, n]): Point => [e - point[0], n - point[1]]));
  const profiles = local(parcel);
  const vertices = profiles.flat();
  const es = vertices.map(p => p[0]), ns = vertices.map(p => p[1]);
  const minE = Math.min(...es), maxE = Math.max(...es), minN = Math.min(...ns), maxN = Math.max(...ns);
  map.setAttribute("viewBox", `${minE - 3} ${-maxN - 3} ${maxE - minE + 6} ${maxN - minN + 6}`);
  map.append(path(profiles, "parcel"), ...buildings.map(p => path(local(p), "building")));
  return map;
}

function planImage(site: Site): string {
  const { terrain: t } = site;
  const stride = Math.max(1, Math.ceil(Math.max(t.width, t.height) / 450));
  const canvas = el("canvas");
  canvas.width = Math.ceil(t.width / stride);
  canvas.height = Math.ceil(t.height / stride);
  const ctx = canvas.getContext("2d")!;
  const image = ctx.createImageData(canvas.width, canvas.height);
  for (let row = 0; row < canvas.height; row++) for (let col = 0; col < canvas.width; col++) {
    const i = row * stride * t.width + col * stride;
    if (!t.status[i]) continue;
    const slope = Number.isFinite(t.slope[i]) ? Math.min(40, t.slope[i]) : 0;
    const shade = (t.z[i] - (t.z[i - 1] || t.z[i])) * 12;
    const color = t.status[i] === 2 ? [183, 190, 176] : [191 + slope, 209 - slope / 4, 170 - slope];
    if (t.status[i] === 2 && (row + col) % 5 < 2) color.fill(153);
    const j = (row * canvas.width + col) * 4;
    image.data.set([...color.map(c => c + (Number.isFinite(shade) ? shade : 0)), 255], j);
  }
  ctx.putImageData(image, 0, 0);
  return canvas.toDataURL();
}

interface PlanOptions {
  site: Site;
  visibility: Visibility;
  features: Feature[];
  selected?: string;
  invalid?: Record<string, DesignIssue[]>;
  checkedTerraces?: Record<string, Point[][][]>;
  points: Point[];
  marker?: Point;
  zoom: number;
  onPick: (point: Point, tolerance: number) => void;
  onSelect?: (id: string) => void;
  onMove?: (index: number, point: Point, tolerance: number) => void;
}

export function renderPlan(config: PlanOptions): { map: SVGSVGElement; overlay: (points: Point[], marker?: Point) => void } {
  const { site, visibility } = config;
  const { pack, terrain: t } = site;
  const w = t.width * t.cell, h = t.height * t.cell;
  const x0 = t.x0 - t.cell / 2, y0 = -t.y0 - t.cell / 2;
  const padding = Math.max(w, h) * 0.08;
  const extentW = (w + 2 * padding) / config.zoom, extentH = (h + 2 * padding) / config.zoom;
  const viewX = x0 + w / 2 - extentW / 2, viewY = y0 + h / 2 - extentH / 2;
  const map = svg("svg", {
    class: "plan-map", viewBox: `${viewX} ${viewY} ${extentW} ${extentH}`,
    role: "img", "aria-label": "North-up terrain plan",
  });
  if (visibility.terrain) map.append(svg("image", {
    x: x0, y: y0, width: w, height: h, href: planImage(site), preserveAspectRatio: "none", style: "image-rendering:pixelated",
  }));
  if (visibility.contours) for (const line of pack.layers.contours) {
    map.append(path([line.line], `contour ${line.status}`, false));
  }
  if (visibility.parcel) map.append(path(pack.layers.parcel.polygons.flat(), "parcel"));
  if (visibility.buildings) for (const building of pack.layers.footprints) {
    map.append(path(building.polygons.flat(), "building"));
  }
  if (visibility.flow) {
    const stride = Math.max(3, Math.ceil(Math.max(t.width, t.height) / 35));
    for (let row = 0; row < t.height; row += stride) for (let col = 0; col < t.width; col += stride) {
      const direction = t.flowDir[row * t.width + col];
      if (!(direction >= 0)) continue;
      const e = t.x0 + col * t.cell, n = t.y0 - row * t.cell;
      const angle = direction * Math.PI / 180, length = t.cell * 1.4;
      const tip: Point = [e + length * Math.sin(angle), n + length * Math.cos(angle)];
      const wing: Point = [tip[0] + length / 2 * Math.sin(angle - 2.5), tip[1] + length / 2 * Math.cos(angle - 2.5)];
      map.append(path([[ [e,n], tip, wing ]], "flow", false));
    }
  }
  if (visibility.spots) for (const spot of pack.layers.spots) {
    map.append(svg("circle", { cx: spot.x, cy: -spot.y, r: t.cell / 4, class: "spot" }));
  }
  const local = (p: Point) => localPoint(p, pack.origin);
  const fromScreen = (event: MouseEvent): { point: Point; tolerance: number } | null => {
    const matrix = map.getScreenCTM();
    if (!matrix) return null;
    const p = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    return { point: [p.x, -p.y], tolerance: 9 / Math.hypot(matrix.a, matrix.b) };
  };
  const handles = svg("g");
  for (const f of config.features) {
    const featureRings = rings(f.geometry_projected).map(line => line.map(local));
    const issues = config.invalid?.[f.id] ?? [];
    const checked = config.checkedTerraces?.[f.id];
    const shape = path(checked?.flat() ?? featureRings, `feature ${f.kind} ${f.id === config.selected ? "selected" : ""}${issues.some(issue => !issue.geometry_projected) ? " invalid" : ""}`, f.kind !== "wall");
    if (issues.length) {
      const title = svg("title");
      title.textContent = issues.map(issue => issue.message).join("\n");
      shape.append(title);
    }
    shape.dataset.feature = f.id;
    shape.addEventListener("click", event => {
      if (!config.onSelect) return;
      event.stopPropagation();
      config.onSelect(f.id);
    });
    map.append(shape);
    if (checked && f.id === config.selected) {
      const editOutline = path(featureRings, "draft-edit-outline");
      editOutline.setAttribute("aria-label", "Draft edit outline");
      map.append(editOutline);
    }
    for (const issue of issues) {
      const geometry = issue.geometry_projected;
      if (!geometry) continue;
      const isArea = geometry.type === "Polygon" || geometry.type === "MultiPolygon";
      const conflict = path(rings(geometry).map(line => line.map(local)), "feature design-conflict", isArea);
      conflict.setAttribute("pointer-events", "none");
      conflict.setAttribute("aria-label", issue.message);
      map.append(conflict);
    }
    if (config.onMove && f.id === config.selected && featureRings.length === 1) {
      const vertices = f.kind === "wall" ? featureRings[0] : featureRings[0].slice(0, -1);
      const radius = extentW / 115;
      vertices.forEach(([e, n], index) => {
        const handle = svg("circle", { cx: e, cy: -n, r: radius, class: "handle", "vector-effect": "non-scaling-stroke" });
        let start: Point;
        handle.addEventListener("pointerdown", event => {
          start = [event.clientX, event.clientY];
          handle.setPointerCapture(event.pointerId);
        });
        handle.addEventListener("pointermove", event => {
          if (!handle.hasPointerCapture(event.pointerId)) return;
          const value = fromScreen(event);
          if (value) {
            handle.setAttribute("cx", String(value.point[0]));
            handle.setAttribute("cy", String(-value.point[1]));
          }
        });
        handle.addEventListener("pointerup", event => {
          if (!handle.hasPointerCapture(event.pointerId)) return;
          const value = fromScreen(event);
          if (value && Math.hypot(event.clientX - start[0], event.clientY - start[1]) > 3) {
            config.onMove?.(index, value.point, value.tolerance);
          }
        });
        handle.addEventListener("pointercancel", () => {
          handle.setAttribute("cx", String(e));
          handle.setAttribute("cy", String(-n));
        });
        handle.addEventListener("click", event => event.stopPropagation());
        handles.append(handle);
      });
    }
  }
  const annotations = svg("g", { "pointer-events": "none" });
  map.append(annotations, handles);
  map.addEventListener("click", event => {
    const value = fromScreen(event);
    if (value) config.onPick(value.point, value.tolerance);
  });
  const overlay = (points: Point[], marker?: Point) => {
    annotations.replaceChildren(path([points], "annotation", false));
    for (const [e, n] of points) annotations.append(svg("circle", { cx: e, cy: -n, r: extentW / 175, class: "point" }));
    if (marker) annotations.append(svg("circle", { cx: marker[0], cy: -marker[1], r: extentW / 125, class: "probe" }));
  };
  overlay(config.points, config.marker);
  const magnitude = 10 ** Math.floor(Math.log10(extentW / 4));
  const scale = [5, 2, 1].map(n => n * magnitude).find(v => v <= extentW / 4) ?? magnitude;
  const s = svg("g", { "pointer-events": "none" });
  const sx = viewX + extentW * 0.04, sy = viewY + extentH * 0.94, labelSize = extentW / 45;
  s.append(svg("path", { d: `M ${sx} ${sy - labelSize / 4} V ${sy} h ${scale} v ${-labelSize / 4}`, class: "scale", "data-scale-m": scale }));
  const label = svg("text", { x: sx, y: sy - labelSize / 2, "font-size": labelSize });
  label.textContent = `${scale} m`;
  const north = svg("text", { x: viewX + extentW * 0.9, y: viewY + extentH * 0.07, "font-size": labelSize * 1.15 });
  north.textContent = "↑ N";
  s.append(label, north);
  map.append(s);
  return { map, overlay };
}

export function designPack(site: Site, features: Feature[], slot: Slot | null): Pack {
  const convert = (f: Feature): Point[][][] => {
    const geometry = f.geometry_projected;
    const polys = geometry.type === "MultiPolygon" ? geometry.coordinates
      : geometry.type === "Polygon" ? [geometry.coordinates] : [];
    return polys.map(p => p.map(r => r.map(v => localPoint(v, site.pack.origin))));
  };
  return { ...site.pack, checks: null,
    options: slot ? [{ option: slot,
      terraces: features.filter(f => f.kind === "terrace" && f.option === slot).map(f => ({
        id: f.id, level_m: f.level_m!, surface: f.material, polygons: convert(f),
      })), walls: features.filter(f => f.kind === "wall" && f.option === slot).map(f => ({
        id: f.id, type: f.material, coords: rings(f.geometry_projected)[0].map(p => localPoint(p, site.pack.origin)),
        samples: [],
      })) }] : [],
    keep: features.filter(f => f.kind === "keep").map(f => ({ id: f.id, kind: f.material, polygons: convert(f) })),
  };
}

export function renderScene(
  container: HTMLElement, site: Site, pack: Pack, slot: Slot | null, visibility: Visibility,
  marker: Point | undefined, onPick: (point: Point) => void, savedCamera?: number[],
  onCamera?: (camera: number[]) => void,
): { fit: () => void; dispose: () => void; north: () => void } {
  const canvas = el("canvas", "three-map");
  canvas.setAttribute("aria-label", "Interactive 3D terrain. Use Plan for numeric and pointer editing.");
  container.append(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setClearColor(0xe7ebe3);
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
  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 5000);
  const controls = new OrbitControls(camera, canvas);
  const compass = el("div", "north-indicator", "↑ N");
  container.append(compass);
  let frame = 0, disposed = false, lost = false;
  const render = () => {
    if (frame || disposed || lost) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      if (!canvas.clientWidth || !canvas.clientHeight) return;
      camera.aspect = canvas.clientWidth / canvas.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(canvas.clientWidth, canvas.clientHeight, false);
      renderer.render(built.scene, camera);
      const a = built.center.clone().project(camera);
      const b = built.center.clone().add(new THREE.Vector3(0, 0, -10)).project(camera);
      const angle = Math.atan2((b.x - a.x) * canvas.clientWidth, (b.y - a.y) * canvas.clientHeight);
      compass.style.transform = `rotate(${angle}rad)`;
    });
  };
  const position = (north: boolean) => {
    controls.target.copy(built.center);
    camera.position.copy(built.center).addScaledVector(
      new THREE.Vector3(north ? 0 : -0.7, 0.95, 1.15).normalize(), built.radius * 2.92);
    controls.update();
    render();
  };
  position(false);
  if (savedCamera?.length === 6) {
    camera.position.set(savedCamera[0], savedCamera[1], savedCamera[2]);
    controls.target.set(savedCamera[3], savedCamera[4], savedCamera[5]);
    controls.update();
  }
  controls.addEventListener("change", () => {
    onCamera?.([...camera.position.toArray(), ...controls.target.toArray()]);
    render();
  });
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
  const failure = el("p", "webgl-failure", "3D context was lost. Switch to Plan while it recovers.");
  canvas.addEventListener("webglcontextlost", event => { event.preventDefault(); lost = true; container.append(failure); });
  canvas.addEventListener("webglcontextrestored", () => { lost = false; failure.remove(); render(); });
  let down: Point = [0, 0];
  canvas.addEventListener("pointerdown", e => { down = [e.clientX, e.clientY]; });
  canvas.addEventListener("click", e => {
    if (Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
    const rect = canvas.getBoundingClientRect();
    const ray = new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2(2 * (e.clientX - rect.left) / rect.width - 1,
      1 - 2 * (e.clientY - rect.top) / rect.height), camera);
    const hit = ray.intersectObject(built.terrain)[0];
    if (hit) {
      const p: Point = [hit.point.x, -hit.point.z];
      placeMarker(p);
      onPick(p);
    }
  });
  return { fit: () => position(false), north: () => position(true), dispose: () => {
    disposed = true;
    cancelAnimationFrame(frame);
    observer.disconnect();
    controls.dispose();
    built.scene.traverse(object => {
      if (!(object instanceof THREE.Mesh || object instanceof THREE.Line || object instanceof THREE.Points)) return;
      object.geometry.dispose();
      for (const material of Array.isArray(object.material) ? object.material : [object.material]) material.dispose();
    });
    renderer.dispose();
    renderer.forceContextLoss();
  } };
}

export function section(site: Site, a: Point, b: Point, draft?: Pack, slot?: Slot | null): HTMLElement {
  const samples = profile(site.pack, site.terrain, a, b);
  const length = samples.at(-1)?.d ?? 0;
  const design = draft && slot ? samples.map(s => {
    const fraction = s.d / (length || 1);
    const z = designHeightAt(draft, site.terrain, slot, a[0] + (b[0] - a[0]) * fraction, a[1] + (b[1] - a[1]) * fraction);
    return s.h === null || !Number.isFinite(z) ? null : z;
  }) : [];
  const known = [...samples.map(s => s.h), ...design].filter((h): h is number => h !== null);
  if (!known.length) return el("div", "empty", "Section lacks terrain coverage.");
  const min = Math.min(...known), max = Math.max(...known);
  const span = Math.max(max - min, 0.5), base = min - span * 0.12;
  const x = (d: number) => 80 + 570 * d / (length || 1);
  const y = (h: number) => 225 - 185 * (h - base) / (span * 1.24);
  const chart = svg("svg", { viewBox: "0 0 698 285", class: "section-chart", role: "img",
    "aria-label": "Section elevation by chainage in metres" });
  for (let i = 0; i <= 4; i++) {
    const h = base + i / 4 * (span * 1.24), d = length * i / 4;
    const text = svg("text", { x: 74, y: y(h) + 4, "text-anchor": "end" });
    text.textContent = h.toFixed(1);
    const chain = svg("text", { x: x(d), y: 247, "text-anchor": "middle" });
    chain.textContent = d.toFixed(1);
    chart.append(svg("line", { x1: 80, x2: 650, y1: y(h), y2: y(h), class: "gridline" }), text, chain);
  }
  for (let i = 1; i < samples.length; i++) {
    const s = samples[i - 1], t = samples[i];
    if (s.h === null || t.h === null) continue;
    const d1 = design[i - 1], d2 = design[i];
    if (d1 != null && d2 != null) {
      chart.append(svg("polygon", { points: `${x(s.d)},${y(s.h)} ${x(t.d)},${y(t.h)} ${x(t.d)},${y(d2)} ${x(s.d)},${y(d1)}`,
        class: d1 + d2 > s.h + t.h ? "fill-area" : "cut-area" }));
      chart.append(svg("line", { x1: x(s.d), y1: y(d1), x2: x(t.d), y2: y(d2), class: "proposed-line" }));
    }
    chart.append(svg("line", { x1: x(s.d), y1: y(s.h), x2: x(t.d), y2: y(t.h),
      class: `existing-line ${s.status === "inferred" || t.status === "inferred" ? "inferred" : ""}` }));
  }
  const first = samples[0], last = samples.at(-1)!;
  const endpoint = (point: typeof first) => point.h === null ? "Unknown" : formatHeight(point.h, point.sigma);
  const label = svg("text", { x: 365, y: 272, "text-anchor": "middle" });
  label.textContent = "Chainage (m)";
  chart.append(label);
  return el("div", "section-plot", el("h3", "", "Elevation (CGVD2013 m)"), chart,
    el("p", "muted", `A ${endpoint(first)} · A′ ${endpoint(last)} · horizontal length ${length.toFixed(2)} m`),
    el("p", "muted", `Sample spacing ${(length / Math.max(1, samples.length - 1)).toFixed(2)} m. Dashed existing segments are inferred. Breaks indicate missing coverage.`));
}

export function probeCard(site: Site, point: Point): HTMLElement {
  const reading = readingAt(site.pack, site.terrain, ...point);
  const [e, n] = projectedPoint(point, site.pack.origin);
  return el("section", "evidence",
    el("p", "coordinates", `${e.toFixed(3)} E · ${n.toFixed(3)} N`),
    el("strong", "hero-value", reading ? formatHeight(reading.h, reading.sigma) : "Unknown elevation"),
    el("p", "muted", reading ? `CGVD2013 · ${reading.status} · 1σ` : "Bilinear sampling requires four supported cells."),
    reading?.slope ? el("p", "", `Slope ${reading.slope.pct.toFixed(1)} ± ${reading.slope.sigma.toFixed(1)} % · ${reading.slope.status}`) : null,
    reading ? el("p", "", reading.prov.source + " · " + reading.prov.acquired) : null,
    reading ? el("p", "muted", reading.prov.method) : null);
}
