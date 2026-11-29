import * as THREE from "three";
import { PLYLoader } from "three/examples/jsm/loaders/PLYLoader.js";
import { TransformControls } from "three/examples/jsm/controls/TransformControls.js";
import type { Pack, Terrain } from "./pack";
import { measuredMeshHeightAt } from "./scene";

const DISPLAY_POINTS = 400_000;
const MAX_FILE_BYTES = 100_000_000;
const radians = Math.PI / 180;

function downloadPlacement(data: object): void {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {
    type: "application/json",
  }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "scan-placement-draft.json";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function mountScanPlacement(
  host: HTMLElement,
  canvas: HTMLCanvasElement,
  scene: THREE.Scene,
  origin: Pack["origin"],
  terrain: Terrain,
  startHeight: number,
  render: () => void,
  switchView: (plan: boolean) => void,
  drag: (active: boolean) => void,
) {
  host.innerHTML = `
    <h2>Place scan</h2>
    <p>Visual draft. Placement does not change the site terrain.</p>
    <div class="placement-actions">
      <button type="button" data-view="plan" aria-pressed="false">Plan view</button>
      <button type="button" data-view="3d" aria-pressed="true">3D view</button>
    </div>
    <label>Local PLY file<input type="file" accept=".ply" data-scan></label>
    <p role="status" data-placement-status>Select a scan to place on the site.</p>
    <fieldset disabled>
      <legend>Scan transform</legend>
      <div class="placement-actions">
        <button type="button" data-mode="translate" aria-pressed="true">Move</button>
        <button type="button" data-mode="rotate" aria-pressed="false">Rotate / tilt</button>
      </div>
      <p>Drag a handle on the map or enter exact values.</p>
      <div class="placement-grid">
        <label>Easting (m)<input type="number" step="0.1" data-value="east"></label>
        <label>Northing (m)<input type="number" step="0.1" data-value="north"></label>
        <label>Elevation (m)<input type="number" step="0.1" data-value="height"></label>
        <label>Heading (°)<input type="number" step="1" data-value="heading"></label>
        <label>East-axis tilt (°)<input type="number" step="1" data-value="eastTilt"></label>
        <label>North-axis tilt (°)<input type="number" step="1" data-value="northTilt"></label>
        <label>Uniform scale<input type="number" step="0.01" min="0.01" max="100" data-value="scale"></label>
        <label>Scan up axis<select data-axis><option value="Z">Z up (RTAB-Map)</option><option value="Y">Y up</option></select></label>
      </div>
      <label><span>Draw through terrain</span><input type="checkbox" data-overlay checked></label>
      <fieldset class="terrain-comparison">
        <legend>Terrain comparison</legend>
        <label class="placement-check"><input type="checkbox" data-compare checked>Color scan by terrain difference</label>
        <div data-comparison>
          <label>Near-terrain tolerance (m)<input type="number" data-tolerance value="0.25" min="0.01" max="10" step="0.01"></label>
          <label class="placement-check"><input type="checkbox" data-near-only>Show only near-terrain points</label>
          <ul class="comparison-legend">
            <li data-class="near">Near terrain</li>
            <li data-class="above">Above terrain</li>
            <li data-class="below">Below terrain</li>
            <li data-class="unknown">Inferred terrain or no coverage</li>
          </ul>
          <p role="status" data-comparison-status></p>
          <p>Vertical difference for displayed points, including walls, snow and other objects.</p>
        </div>
      </fieldset>
      <div class="placement-actions">
        <button type="button" data-reset>Reset</button>
        <button type="button" data-download>Save placement</button>
        <button type="button" data-load>Restore placement</button>
        <input type="file" accept=".json" data-draft hidden>
      </div>
    </fieldset>
    <small data-coordinates></small>
  `;
  const status = host.querySelector<HTMLElement>("[data-placement-status]")!;
  const fields = host.querySelector<HTMLFieldSetElement>("fieldset")!;
  host.querySelector<HTMLElement>("[data-coordinates]")!.textContent =
    `${origin.crs} · heights ${origin.vdatum} · values locate the scan pivot`;
  const input = (key: string) => host.querySelector<HTMLInputElement>(`[data-value="${key}"]`)!;
  const axis = host.querySelector<HTMLSelectElement>("[data-axis]")!;
  const overlay = host.querySelector<HTMLInputElement>("[data-overlay]")!;
  const compare = host.querySelector<HTMLInputElement>("[data-compare]")!;
  const nearOnly = host.querySelector<HTMLInputElement>("[data-near-only]")!;
  const tolerance = host.querySelector<HTMLInputElement>("[data-tolerance]")!;
  const comparison = host.querySelector<HTMLElement>("[data-comparison]")!;
  const comparisonStatus = host.querySelector<HTMLElement>("[data-comparison-status]")!;
  const palette = [0x14e290, 0xffa900, 0x3b85ff, 0x83838f].map(value => new THREE.Color(value));
  let timer: number | undefined;
  let comparisonLimit = 0.25;

  const pivot = new THREE.Group();
  pivot.rotation.order = "YXZ";
  pivot.visible = false;
  scene.add(pivot);
  let handles: TransformControls | undefined;
  let active = false;
  let points: THREE.Points<THREE.BufferGeometry, THREE.PointsMaterial> | undefined;
  let source: { positions: Float32Array; colors?: Float32Array; name: string; sha256: string;
    low: THREE.Vector3; high: THREE.Vector3 } | undefined;
  let sourcePivot = new THREE.Vector3();
  let generation = 0;

  const syncFields = () => {
    const { x, y, z } = pivot.position;
    const rotation = pivot.rotation;
    for (const [key, value] of Object.entries({
      east: origin.e + x, north: origin.n - z, height: origin.h + y,
      heading: -rotation.y / radians, eastTilt: rotation.x / radians,
      northTilt: -rotation.z / radians, scale: pivot.scale.x,
    })) input(key).value = String(Number(value.toFixed(4)));
  };

  function updateComparison(): void {
    timer = undefined;
    if (!points || !source) return;
    const { geometry, material } = points;
    if (!compare.checked) {
      geometry.setIndex(null);
      if (source.colors) geometry.setAttribute("color", new THREE.BufferAttribute(source.colors, 3));
      else geometry.deleteAttribute("color");
      material.vertexColors = !!source.colors;
      material.color.setHex(source.colors ? 0xffffff : 0x20aabb);
      material.needsUpdate = true;
      render();
      return;
    }
    const limit = comparisonLimit;
    const positions = geometry.getAttribute("position");
    const colors = new Float32Array(positions.count * 3);
    const near = nearOnly.checked ? new Uint32Array(positions.count) : undefined;
    const counts = [0, 0, 0, 0];
    const p = new THREE.Vector3();
    pivot.updateWorldMatrix(true, false);
    for (let i = 0; i < positions.count; i++) {
      p.fromBufferAttribute(positions, i).applyMatrix4(pivot.matrixWorld);
      const delta = p.y - measuredMeshHeightAt(terrain, p.x, -p.z);
      const group = !Number.isFinite(delta) ? 3 : delta > limit ? 1 : delta < -limit ? 2 : 0;
      if (group === 0 && near) near[counts[0]!] = i;
      counts[group]!++;
      palette[group]!.toArray(colors, i * 3);
    }
    geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    geometry.setIndex(near ? new THREE.BufferAttribute(near.subarray(0, counts[0]), 1) : null);
    material.vertexColors = true;
    material.color.setHex(0xffffff);
    material.needsUpdate = true;
    const [close, above, below, unknown] = counts.map(value => value.toLocaleString());
    comparisonStatus.textContent = `${close} near · ${above} above · ${below} below · ${unknown} unclassified`;
    render();
  }

  function queueComparison(): void {
    if (active && points && compare.checked && timer === undefined) {
      comparisonStatus.textContent = "Updating terrain comparison…";
      timer = window.setTimeout(updateComparison, 120);
    }
  }

  compare.addEventListener("change", () => {
    window.clearTimeout(timer);
    comparison.hidden = !compare.checked;
    updateComparison();
  });
  nearOnly.addEventListener("change", queueComparison);
  tolerance.addEventListener("change", () => {
    if (tolerance.validity.valid && Number.isFinite(tolerance.valueAsNumber)) {
      comparisonLimit = tolerance.valueAsNumber;
    } else {
      tolerance.value = String(comparisonLimit);
    }
    queueComparison();
  });

  function reset(): void {
    pivot.position.set(0, startHeight, 0);
    pivot.rotation.set(0, 0, 0, "YXZ");
    pivot.scale.setScalar(1);
    syncFields();
    queueComparison();
    render();
  }

  function clearPoints(): void {
    if (points) {
      pivot.remove(points);
      points.geometry.dispose();
      points.material.dispose();
      points = undefined;
    }
  }

  function rebuildPoints(): void {
    if (!source) return;
    clearPoints();
    const yUp = axis.value === "Y";
    sourcePivot = source.low.clone().lerp(source.high, 0.5);
    if (yUp) sourcePivot.y = source.low.y;
    else sourcePivot.z = source.low.z;
    const positions = new Float32Array(source.positions.length);
    for (let i = 0; i < positions.length; i += 3) {
      const x = source.positions[i]! - sourcePivot.x;
      const y = source.positions[i + 1]! - sourcePivot.y;
      const z = source.positions[i + 2]! - sourcePivot.z;
      positions[i] = x;
      positions[i + 1] = yUp ? y : z;
      positions[i + 2] = yUp ? z : -y;
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    if (source.colors) geometry.setAttribute("color", new THREE.BufferAttribute(source.colors, 3));
    points = new THREE.Points(geometry, new THREE.PointsMaterial({
      size: 0.07, vertexColors: !!source.colors, color: source.colors ? 0xffffff : 0x20aabb,
      depthTest: !overlay.checked, depthWrite: !overlay.checked,
    }));
    points.renderOrder = 1;
    pivot.add(points);
    queueComparison();
    render();
  }

  host.querySelector<HTMLInputElement>("[data-scan]")!.addEventListener("change", async event => {
    const file = (event.target as HTMLInputElement).files?.[0];
    if (!file) return;
    const request = ++generation;
    source = undefined;
    comparisonStatus.textContent = "";
    handles?.detach();
    clearPoints();
    fields.disabled = true;
    render();
    try {
      if (!/\.ply$/i.test(file.name) || file.size > MAX_FILE_BYTES) {
        throw new Error("Choose a PLY file smaller than 100 MB.");
      }
      status.textContent = "Reading scan…";
      const bytes = await file.arrayBuffer();
      const prefix = new TextDecoder().decode(bytes.slice(0, 16_384));
      const header = /^ply\r?\n[\s\S]*?^end_header\r?\n/m.exec(prefix)?.[0] ?? "";
      const vertices = Number(/^element vertex (\d+)\r?$/m.exec(header)?.[1]);
      if (!/^ply\r?\n/.test(header) || !Number.isSafeInteger(vertices) ||
          vertices < 1 || vertices > 5_000_000) {
        throw new Error("The PLY must contain 1 to 5 million vertices.");
      }
      if (Array.from(header.matchAll(/^element ([^ ]+) (\d+)\r?$/gm))
          .some(match => match[1] !== "vertex" && Number(match[2]) > 0)) {
        throw new Error("Choose a PLY point cloud with vertices only.");
      }
      const digest = await crypto.subtle.digest("SHA-256", bytes);
      if (generation !== request) return;
      const geometry = new PLYLoader().parse(bytes);
      try {
        const positions = geometry.getAttribute("position");
        const color = geometry.getAttribute("color");
        if (!positions || positions.count !== vertices) throw new Error("Incomplete PLY vertex data.");
        const sampled = new Float32Array(Math.min(positions.count, DISPLAY_POINTS) * 3);
        const colors = color ? new Float32Array(sampled.length) : undefined;
        const low = new THREE.Vector3(Infinity, Infinity, Infinity);
        const high = new THREE.Vector3(-Infinity, -Infinity, -Infinity);
        const point = new THREE.Vector3();
        for (let i = 0; i < sampled.length / 3; i++) {
          const j = Math.floor(i * positions.count / (sampled.length / 3));
          point.fromBufferAttribute(positions, j);
          if (!Number.isFinite(point.x) || !Number.isFinite(point.y) || !Number.isFinite(point.z)) {
            throw new Error("The PLY contains invalid coordinates.");
          }
          if (Math.max(Math.abs(point.x), Math.abs(point.y), Math.abs(point.z)) > 10_000) {
            throw new Error("Export the PLY in scan-local coordinates before placing it.");
          }
          point.toArray(sampled, i * 3);
          low.min(point);
          high.max(point);
          if (color) colors!.set([color.getX(j), color.getY(j), color.getZ(j)], i * 3);
        }
        source = {
          positions: sampled, colors, name: file.name, low, high,
          sha256: Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join(""),
        };
        rebuildPoints();
        fields.disabled = false;
        if (active) handles?.attach(pivot);
        reset();
        status.textContent = `${file.name} · ${vertices.toLocaleString()} points · showing ${(sampled.length / 3).toLocaleString()}`;
      } finally {
        geometry.dispose();
      }
    } catch (error) {
      if (generation === request) status.textContent = error instanceof Error ? error.message : "Unable to read scan.";
    }
  });

  for (const field of host.querySelectorAll<HTMLInputElement>("[data-value]")) {
    field.addEventListener("change", () => {
      const east = input("east").valueAsNumber;
      const north = input("north").valueAsNumber;
      const height = input("height").valueAsNumber;
      const heading = input("heading").valueAsNumber;
      const eastTilt = input("eastTilt").valueAsNumber;
      const northTilt = input("northTilt").valueAsNumber;
      const scale = input("scale").valueAsNumber;
      if ([east, north, height, heading, eastTilt, northTilt, scale].every(Number.isFinite) &&
          scale >= 0.01 && scale <= 100) {
        pivot.position.set(east - origin.e, height - origin.h, origin.n - north);
        pivot.rotation.set(eastTilt * radians, -heading * radians, -northTilt * radians, "YXZ");
        pivot.scale.setScalar(scale);
        queueComparison();
        render();
      } else syncFields();
    });
  }
  axis.addEventListener("change", rebuildPoints);
  overlay.addEventListener("change", () => {
    if (!points) return;
    points.material.depthTest = points.material.depthWrite = !overlay.checked;
    render();
  });
  host.querySelector("[data-reset]")!.addEventListener("click", reset);
  host.querySelector("[data-download]")!.addEventListener("click", () => {
    if (!source) return;
    downloadPlacement({
      version: 1, kind: "visual_scan_placement", source: source.name, scan_sha256: source.sha256,
      origin, source_up_axis: axis.value, source_pivot: sourcePivot.toArray(),
      pivot: { easting: origin.e + pivot.position.x, northing: origin.n - pivot.position.z,
        elevation: origin.h + pivot.position.y },
      quaternion_three_east_up_south: pivot.quaternion.toArray(), uniform_scale: pivot.scale.x,
    });
  });
  const draftFile = host.querySelector<HTMLInputElement>("[data-draft]")!;
  host.querySelector("[data-load]")!.addEventListener("click", () => draftFile.click());
  draftFile.addEventListener("change", async () => {
    const file = draftFile.files?.[0];
    draftFile.value = "";
    const scan = source;
    if (!file || !scan) return;
    try {
      if (file.size > 8192) throw new Error("Choose a saved placement JSON.");
      const draft = JSON.parse(await file.text());
      if (source !== scan) return;
      const savedOrigin = draft?.origin;
      if (draft?.version !== 1 || draft.kind !== "visual_scan_placement" ||
          draft.scan_sha256 !== scan.sha256 || savedOrigin?.crs !== origin.crs ||
          savedOrigin.vdatum !== origin.vdatum || savedOrigin.e !== origin.e ||
          savedOrigin.n !== origin.n || savedOrigin.h !== origin.h) {
        throw new Error("This placement belongs to a different scan or site coordinate frame.");
      }
      const { easting, northing, elevation } = draft.pivot ?? {};
      const rotation = draft.quaternion_three_east_up_south;
      const scale = draft.uniform_scale;
      if (!Array.isArray(rotation) || rotation.length !== 4 ||
          ![easting, northing, elevation, scale, ...rotation].every(Number.isFinite) ||
          Math.abs(Math.hypot(...rotation) - 1) > 1e-6 ||
          scale < 0.01 || scale > 100 || !["Y", "Z"].includes(draft.source_up_axis)) {
        throw new Error("The placement file has invalid coordinates or transform values.");
      }
      axis.value = draft.source_up_axis;
      rebuildPoints();
      pivot.position.set(easting - origin.e, elevation - origin.h, origin.n - northing);
      pivot.quaternion.fromArray(rotation);
      pivot.scale.setScalar(scale);
      syncFields();
      queueComparison();
      render();
      status.textContent = `Restored placement · ${scan.name}`;
    } catch (error) {
      status.textContent = error instanceof Error ? error.message : "Unable to read the placement.";
    }
  });

  for (const button of host.querySelectorAll<HTMLButtonElement>("[data-view]")) {
    button.addEventListener("click", () => {
      for (const item of host.querySelectorAll("[data-view]")) item.setAttribute("aria-pressed", String(item === button));
      switchView(button.dataset.view === "plan");
    });
  }
  for (const button of host.querySelectorAll<HTMLButtonElement>("[data-mode]")) {
    button.addEventListener("click", () => {
      for (const item of host.querySelectorAll("[data-mode]")) item.setAttribute("aria-pressed", String(item === button));
      handles?.setMode(button.dataset.mode === "rotate" ? "rotate" : "translate");
      render();
    });
  }

  return {
    activate(enabled: boolean, camera: THREE.Camera) {
      active = enabled;
      if (!handles && enabled) {
        handles = new TransformControls(camera, canvas);
        handles.setSize(0.7);
        scene.add(handles.getHelper());
        handles.addEventListener("change", render);
        handles.addEventListener("objectChange", () => {
          syncFields();
          queueComparison();
        });
        handles.addEventListener("dragging-changed", event => drag(active && Boolean(event.value)));
      }
      if (handles) {
        handles.camera = camera;
        handles.enabled = enabled;
        if (enabled && points) handles.attach(pivot);
        else handles.detach();
      }
      pivot.visible = enabled;
      queueComparison();
      render();
    },
  };
}
