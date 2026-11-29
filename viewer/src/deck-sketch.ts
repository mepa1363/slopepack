import * as THREE from "three";
import type { Pack, Point, Terrain } from "./pack";
import { sampleGround } from "./exploration-geometry";
import { toThree } from "./scene";

const maxCorners = 64;
const tolerance = 0.001;
type Corner = { point: Point; height: number };

function cross(a: Point, b: Point, c: Point): number {
  return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
}

function segmentsMeet(a: Point, b: Point, c: Point, d: Point): boolean {
  const side = (p: Point, q: Point, r: Point) => {
    const value = cross(p, q, r);
    return Math.abs(value) < tolerance ? 0 : Math.sign(value);
  };
  const on = (p: Point, q: Point, r: Point) => r.every((value, index) =>
    value >= Math.min(p[index]!, q[index]!) - tolerance &&
    value <= Math.max(p[index]!, q[index]!) + tolerance);
  const abC = side(a, b, c), abD = side(a, b, d);
  const cdA = side(c, d, a), cdB = side(c, d, b);
  return (abC * abD < 0 && cdA * cdB < 0) ||
    (abC === 0 && on(a, b, c)) || (abD === 0 && on(a, b, d)) ||
    (cdA === 0 && on(c, d, a)) || (cdB === 0 && on(c, d, b));
}

function areaOf(points: Point[]): number {
  const first = points[0]!;
  return Math.abs(points.slice(1, -1).reduce(
    (sum, point, index) => sum + cross(first, point, points[index + 2]!), 0,
  )) / 2;
}

function validOutline(points: Point[]): boolean {
  if (points.length < 3 || areaOf(points) < 0.01) return false;
  for (let i = 0; i < points.length; i++) {
    const a = points[i]!, b = points[(i + 1) % points.length]!;
    for (let j = i + 1; j < points.length; j++) {
      const c = points[j]!, d = points[(j + 1) % points.length]!;
      if (Math.hypot(a[0] - c[0], a[1] - c[1]) < tolerance) return false;
      if (c !== b && d !== a && segmentsMeet(a, b, c, d)) return false;
    }
    const next = points[(i + 2) % points.length]!;
    if (Math.abs(cross(a, b, next)) < tolerance &&
        (b[0] - a[0]) * (next[0] - b[0]) + (b[1] - a[1]) * (next[1] - b[1]) < 0) return false;
  }
  return true;
}

export function mountDeckSketch(
  panel: HTMLElement, terrain: Terrain, origin: Pack["origin"], render: () => void,
) {
  const group = new THREE.Group();
  const markerGeometry = new THREE.SphereGeometry(0.115, 12, 8);
  const markerColor = new THREE.MeshBasicMaterial({ color: 0xffe08a, depthTest: false, depthWrite: false });
  const selectedColor = new THREE.MeshBasicMaterial({ color: 0xffffff, depthTest: false, depthWrite: false });
  const line = new THREE.LineSegments(new THREE.BufferGeometry(),
    new THREE.LineBasicMaterial({ color: 0xffd365, depthTest: false, depthWrite: false }));
  line.renderOrder = 2;
  group.add(line);
  const corners = new THREE.Group();
  group.add(corners);

  panel.innerHTML = `
    <h3>Draw a deck footprint</h3>
    <p>Click or tap each deck corner in order. Drag to move the view. Switch to Plan view to check the outline against the parcel.</p>
    <div class="placement-actions">
      <button type="button" data-sketch-undo>Undo</button>
      <button type="button" data-sketch-close>Close outline</button>
      <button type="button" data-sketch-clear>Clear</button>
    </div>
    <div class="placement-actions" data-sketch-corners role="group" aria-label="Move a corner"></div>
    <p role="status" data-sketch-status></p>
    <div class="placement-actions">
      <button type="button" data-sketch-save>Save footprint</button>
      <button type="button" data-sketch-open>Open footprint</button>
      <input type="file" accept=".json,application/json" data-sketch-file hidden>
    </div>
  `;
  const control = (name: string) => panel.querySelector<HTMLButtonElement>(`[data-sketch-${name}]`)!;
  const status = panel.querySelector<HTMLElement>("[data-sketch-status]")!;
  const cornerList = panel.querySelector<HTMLElement>("[data-sketch-corners]")!;
  const file = panel.querySelector<HTMLInputElement>("[data-sketch-file]")!;
  const sceneOrigin = { e: origin.e, n: origin.n, h: origin.h };
  let vertices: Corner[] = [];
  let closed = false;
  let selected: number | null = null;
  const history: { vertices: Corner[]; closed: boolean }[] = [];
  function update(next: Corner[], close: boolean): void {
    const rebuildCorners = next.length !== vertices.length;
    history.push({ vertices, closed });
    vertices = next;
    closed = close;
    selected = null;
    draw(rebuildCorners);
  }

  function draw(rebuildCorners = true): void {
    const points = vertices.map(corner => corner.point);
    corners.clear();
    const segments: THREE.Vector3[] = [];
    for (const [index, { point, height }] of vertices.entries()) {
      const marker = new THREE.Mesh(markerGeometry, index === selected ? selectedColor : markerColor);
      marker.position.copy(toThree(...point, height));
      marker.renderOrder = 3;
      corners.add(marker);
      const ground = sampleGround(terrain, point);
      if (ground !== null && Math.abs(height - ground) > 0.13) {
        segments.push(marker.position, toThree(...point, ground + 0.12));
      }
    }
    const edges = closed ? points.length : points.length - 1;
    for (let index = 0; index < edges; index++) {
      const next = (index + 1) % points.length;
      const [e0, n0] = points[index]!;
      const [e1, n1] = points[next]!;
      const h0 = sampleGround(terrain, points[index]!) ?? vertices[index]!.height;
      const h1 = sampleGround(terrain, points[next]!) ?? vertices[next]!.height;
      const steps = Math.max(1, Math.ceil(Math.hypot(e1 - e0, n1 - n0) / 0.2));
      let last: THREE.Vector3 | null = null;
      for (let step = 0; step <= steps; step++) {
        const fraction = step / steps;
        const point: Point = [e0 + (e1 - e0) * fraction, n0 + (n1 - n0) * fraction];
        const height = sampleGround(terrain, point) ?? h0 + (h1 - h0) * fraction;
        const current = toThree(...point, height + 0.12);
        if (last) segments.push(last, current);
        last = current;
      }
    }
    line.geometry.dispose();
    line.geometry = new THREE.BufferGeometry().setFromPoints(segments);
    if (rebuildCorners) {
      cornerList.replaceChildren(...points.map((_, index) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = `Corner ${index + 1}`;
        button.setAttribute("aria-label", `Move corner ${index + 1}`);
        button.addEventListener("click", () => {
          selected = selected === index ? null : index;
          draw(false);
        });
        return button;
      }));
    }
    [...cornerList.children].forEach((button, index) =>
      button.setAttribute("aria-pressed", String(index === selected)));
    control("undo").disabled = !history.length;
    control("clear").disabled = !points.length;
    control("close").disabled = points.length < 3;
    control("close").textContent = closed ? "Reopen outline" : "Close outline";
    control("save").disabled = !closed;
    const summary = closed ? `Approximate plan area ${areaOf(points).toFixed(1)} m².` :
      `${points.length} ${points.length === 1 ? "corner" : "corners"} placed.`;
    status.textContent = selected === null ? summary :
      `${summary} Click a new location for corner ${selected + 1}.`;
    render();
  }

  control("undo").addEventListener("click", () => {
    const before = history.pop();
    if (!before) return;
    ({ vertices, closed } = before);
    selected = null;
    draw();
  });
  control("close").addEventListener("click", () => {
    if (!closed && !validOutline(vertices.map(corner => corner.point))) {
      status.textContent = "The outline crosses or overlaps itself, or has no area. Move or undo a corner.";
      return;
    }
    update(vertices, !closed);
  });
  control("clear").addEventListener("click", () => update([], false));
  control("save").addEventListener("click", () => {
    const draft = {
      version: 1, kind: "deck-footprint", crs: origin.crs, origin: sceneOrigin,
      corners_en_m: vertices.map(({ point: [east, north] }) => [east + origin.e, north + origin.n]),
      anchor_elevations_m: vertices.map(({ height }) => height + origin.h),
      vertical_datum: origin.vdatum,
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(draft, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "deck-footprint.json";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  control("open").addEventListener("click", () => file.click());
  file.addEventListener("change", async () => {
    const input = file.files?.[0];
    file.value = "";
    if (!input) return;
    try {
      if (input.size > 65536) throw new Error();
      const draft = JSON.parse(await input.text());
      if (draft.version !== 1 || draft.kind !== "deck-footprint" || draft.crs !== origin.crs ||
          draft.vertical_datum !== origin.vdatum ||
          draft.origin?.e !== origin.e || draft.origin?.n !== origin.n || draft.origin?.h !== origin.h ||
          !Array.isArray(draft.corners_en_m) || draft.corners_en_m.length > maxCorners ||
          !Array.isArray(draft.anchor_elevations_m) || draft.anchor_elevations_m.length !== draft.corners_en_m.length ||
          !draft.anchor_elevations_m.every(Number.isFinite)) throw new Error();
      const restored: Point[] = draft.corners_en_m.map((corner: unknown) => {
        if (!Array.isArray(corner) || corner.length !== 2 || !corner.every(Number.isFinite)) throw new Error();
        return [corner[0] - origin.e, corner[1] - origin.n];
      });
      if (!validOutline(restored) || restored.some(point => !withinScene(point))) throw new Error();
      update(restored.map((point, index) => ({ point, height: draft.anchor_elevations_m[index] - origin.h })), true);
    } catch {
      status.textContent = "Could not open this footprint. Choose a valid draft saved from this site.";
    }
  });

  draw();
  function withinScene([east, north]: Point): boolean {
    return east >= terrain.x0 && east <= terrain.x0 + (terrain.width - 1) * terrain.cell &&
      north <= terrain.y0 && north >= terrain.y0 - (terrain.height - 1) * terrain.cell;
  }
  function pick(hit: THREE.Vector3 | undefined): void {
    const point: Point | null = hit ? [hit.x, -hit.z] : null;
    if (!hit || !point || !withinScene(point)) {
      status.textContent = "No terrain or scan point here. Try another spot or switch to Plan view.";
      return;
    }
    if (selected === null && closed) {
      status.textContent = "Select a corner to move it, or reopen the outline to add points.";
      return;
    }
    if (selected === null && vertices.length >= maxCorners) {
      status.textContent = `The footprint can have up to ${maxCorners} corners.`;
      return;
    }
    const next = [...vertices];
    const index = selected ?? vertices.length;
    next[index] = { point, height: hit.y };
    const points = next.map(corner => corner.point);
    if ((closed && !validOutline(points)) || points.some((p, i) => i !== index &&
        Math.hypot(p[0] - point[0], p[1] - point[1]) < tolerance)) {
      status.textContent = "Choose a distinct corner that keeps the outline from crossing.";
      return;
    }
    update(next, closed);
  }
  return { group, pick };
}
