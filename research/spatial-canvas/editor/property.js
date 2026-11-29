import { scanRegistrationCheck } from "./property-inspection.js";
import { bindPropertyConcept } from "./property-concept.js";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { unzipSync, strFromU8 } from "three/addons/libs/fflate.module.js";
import { decodeTerrain, inflateGzip } from "../../../viewer/src/pack.ts";
import {
  buildScene,
  buildTerrain,
  measuredMeshHeightAt,
} from "../../../viewer/src/scene.ts";
import { mountObservations } from "../../../viewer/src/observations.ts";
import { mountDeckSketch } from "../../../viewer/src/deck-sketch.ts";

const ui = Object.fromEntries(
  [...document.querySelectorAll("[id]")].map((el) => [el.id, el]),
);
const filenames = [
  "pack.json",
  "terrain.bin.gz",
  "positions.bin",
  "colors.bin",
  "cad.svg",
  "site.dxf",
];
const limit = 96 * 1024 * 1024;
async function readWorkspace(blob) {
  if (blob.size > limit) throw Error("Workspace exceeds the size limit.");
  let bytes = 0;
  const files = unzipSync(new Uint8Array(await blob.arrayBuffer()), {
    filter(entry) {
      if (![...filenames, "workspace.json"].includes(entry.name)) return false;
      bytes += entry.originalSize;
      if (bytes > limit) throw Error("Workspace exceeds the size limit.");
      return true;
    },
  });
  const json = (name) => JSON.parse(strFromU8(files[name]));
  const meta = json("workspace.json");
  if (
    meta.version !== 1 ||
    meta.units !== "m" ||
    !Number.isSafeInteger(meta.display_points) ||
    meta.display_points <= 0 ||
    !Number.isSafeInteger(meta.source_points) ||
    meta.source_points < meta.display_points ||
    files["positions.bin"]?.length !== meta.display_points * 12 ||
    files["colors.bin"]?.length !== meta.display_points * 3
  )
    throw Error("Invalid scan dimensions.");
  await Promise.all(
    filenames.map(async (name) => {
      const hash = await crypto.subtle.digest("SHA-256", files[name]);
      const hex = [...new Uint8Array(hash)]
        .map((b) => b.toString(16).padStart(2, "0"))
        .join("");
      if (hex !== meta.files[name])
        throw Error("Workspace checksum mismatch for " + name);
    }),
  );
  const pack = json("pack.json");
  const grid = files["terrain.bin.gz"];
  const terrain = decodeTerrain(pack, await inflateGzip(grid.slice().buffer));
  if (!terrain.observations)
    throw Error("Missing paired surface observations.");
  return { pack, terrain, meta, files };
}

function sourceMesh(terrain, pack, index) {
  const z = terrain.observations[index].map((v) => v - pack.origin.h);
  const status = Uint8Array.from(z, (v) => (Number.isFinite(v) ? 1 : 0));
  const mesh = buildTerrain({ ...terrain, z, status });
  const colors = mesh.geometry.getAttribute("color");
  const low = new THREE.Color(0x9dad89),
    high = new THREE.Color(0xae8056),
    color = new THREE.Color();
  for (let i = 0; i < z.length; i++) {
    const delta = terrain.observations[2][i];
    color
      .copy(low)
      .lerp(
        high,
        index === 1 && Number.isFinite(delta)
          ? THREE.MathUtils.clamp(delta / 5, 0, 1)
          : 0,
      );
    colors.setXYZ(i, color.r, color.g, color.b);
  }
  mesh.visible = false;
  return mesh;
}

function scanCloud(files) {
  const geometry = new THREE.BufferGeometry();
  const xyz = new Float32Array(files["positions.bin"].slice().buffer);
  if (!xyz.every(Number.isFinite)) throw Error("Invalid scan coordinates.");
  geometry.setAttribute("position", new THREE.BufferAttribute(xyz, 3));
  const lut = Float32Array.from(
    { length: 256 },
    (_, i) =>
      THREE.ColorManagement.toWorkingColorSpace(
        new THREE.Color(i / 255, 0, 0),
        THREE.SRGBColorSpace,
      ).r,
  );
  geometry.setAttribute(
    "color",
    new THREE.BufferAttribute(
      Float32Array.from(files["colors.bin"], (v) => lut[v]),
      3,
    ),
  );
  geometry.computeBoundingSphere();
  return new THREE.Points(
    geometry,
    new THREE.PointsMaterial({ size: 0.065, vertexColors: true }),
  );
}

function compareScanToGround(cloud, terrain) {
  const positions = cloud.geometry.getAttribute("position");
  const differences = [];
  for (let i = 0; i < positions.count; i++) {
    const ground = measuredMeshHeightAt(
      terrain,
      positions.getX(i),
      -positions.getZ(i),
    );
    if (Number.isFinite(ground)) differences.push(positions.getY(i) - ground);
  }
  if (!differences.length)
    return "No displayed scan points overlap measured ground.";
  differences.sort((a, b) => a - b);
  const mid = Math.floor(differences.length / 2);
  const median =
    differences.length % 2
      ? differences[mid]
      : (differences[mid] + differences[mid - 1]) / 2;
  return (
    differences.length.toLocaleString() +
    " displayed points overlap measured terrain. Median scan elevation is " +
    Math.abs(median).toFixed(2) +
    " m " +
    (median < 0 ? "below" : "above") +
    " that terrain. This comparison includes objects as well as ground."
  );
}

function showWorkspace({ pack, terrain, meta, files }) {
  const renderer = new THREE.WebGLRenderer({
    canvas: ui.world,
    antialias: true,
  });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
  const built = buildScene(pack, terrain);
  const { scene, groups } = built;
  scene.background = new THREE.Color(0xe6ebe3);
  groups.flow.visible = groups.spots.visible = groups.contours.visible = false;
  const surfaces = {
    ground: built.terrain,
    dtm: sourceMesh(terrain, pack, 0),
    dsm: sourceMesh(terrain, pack, 1),
  };
  const cloud = scanCloud(files);
  scene.add(surfaces.dtm, surfaces.dsm, cloud);
  const yard = cloud.geometry.boundingSphere;
  let scanGate = null;
  let camera,
    controls,
    planRadius,
    drawing = false;
  const urls = [];
  const events = new AbortController();
  const on = (el, event, handler) =>
    el.addEventListener(event, handler, { signal: events.signal });
  const render = () => {
    if (camera && ui.drawing.hidden) renderer.render(scene, camera);
  };
  function resize() {
    const { clientWidth: w, clientHeight: h } = ui.stage;
    if (!w || !h || !camera) return;
    renderer.setSize(w, h, false);
    if (camera.isOrthographicCamera) {
      camera.left = (-planRadius * w) / h;
      camera.right = -camera.left;
      camera.top = planRadius;
      camera.bottom = -planRadius;
    } else camera.aspect = w / h;
    camera.updateProjectionMatrix();
    render();
  }
  function view(mode) {
    const site = mode === "site";
    const focus = site ? built.center : yard.center;
    const radius = Math.max(3, site ? built.radius : yard.radius);
    const aspect = ui.stage.clientWidth / Math.max(1, ui.stage.clientHeight);
    controls?.dispose();
    ui.drawing.hidden = true;
    ui.layers.hidden = false;
    if (mode === "plan") {
      planRadius = (radius * 1.15) / Math.min(1, aspect);
      camera = new THREE.OrthographicCamera(
        -1,
        1,
        1,
        -1,
        0.01,
        built.radius * 10 + 1000,
      );
      camera.up.set(0, 0, -1);
      camera.position.copy(focus).y += built.radius * 3 + 50;
    } else {
      camera = new THREE.PerspectiveCamera(
        48,
        aspect,
        0.05,
        built.radius * 10 + 1000,
      );
      const offset = new THREE.Vector3(0.95, 0.78, 1)
        .normalize()
        .multiplyScalar((radius * 2.65) / Math.min(1, aspect));
      camera.position.copy(focus).add(offset);
    }
    controls = new OrbitControls(camera, ui.world);
    controls.target.copy(focus);
    controls.enableRotate = mode !== "plan";
    if (mode === "plan") {
      controls.mouseButtons.LEFT = THREE.MOUSE.PAN;
      controls.touches.ONE = THREE.TOUCH.PAN;
    } else controls.maxPolarAngle = Math.PI * 0.49;
    controls.addEventListener("change", render);
    controls.update();
    resize();
  }
  for (const mode of ["yard", "site", "plan"])
    on(ui[mode], "click", () => view(mode));
  on(ui.cad, "click", () => {
    ui.drawing.hidden = false;
    ui.layers.hidden = true;
  });
  const addUrl = (name, type) => {
    const url = URL.createObjectURL(new Blob([files[name]], { type }));
    urls.push(url);
    return url;
  };
  ui.drawing.src = addUrl("cad.svg", "image/svg+xml");
  ui.dxf.href = addUrl("site.dxf", "application/dxf");
  ui.cadinfo.textContent =
    meta.cad_entities +
    " drawing entities · metres. The plan and DXF use this terrain pack.";
  ui.observations.replaceChildren();
  mountObservations(ui.observations, pack, terrain);
  const sketch = mountDeckSketch(ui.sketch, terrain, pack.origin, render);
  scene.add(sketch.group);
  function setDrawing(enabled) {
    drawing = enabled;
    ui.sketch.hidden = !enabled;
    ui.draw.setAttribute("aria-pressed", String(enabled));
  }
  function updateLayers() {
    if (scanGate?.result === "mesh-only") {
      ui.scan.checked = false;
      if (ui.surface.value === "none") ui.surface.value = "ground";
    } else if (ui.surface.value === "none") ui.scan.checked = true;
    ui.scan.disabled =
      ui.surface.value === "none" || scanGate?.result === "mesh-only";
    for (const [key, mesh] of Object.entries(surfaces)) {
      mesh.visible = key === ui.surface.value;
      mesh.material.transparent = ui.scan.checked;
      mesh.material.depthWrite = !ui.scan.checked;
      mesh.material.opacity = ui.scan.checked ? 0.33 : 1;
    }
    cloud.visible = ui.scan.checked;
    groups.outlines.visible = ui.outlines.checked;
    if (ui.surface.value !== "ground") setDrawing(false);
    render();
  }
  on(ui.draw, "click", () => {
    if (!ui.drawing.hidden) view("plan");
    ui.surface.value = "ground";
    updateLayers();
    setDrawing(!drawing);
  });
  for (const el of [ui.surface, ui.scan, ui.outlines])
    on(el, "change", updateLayers);
  const pointers = new Set();
  let start;
  on(ui.world, "pointerdown", (e) => {
    pointers.add(e.pointerId);
    start =
      pointers.size === 1 && e.button === 0
        ? [e.pointerId, e.clientX, e.clientY]
        : null;
  });
  on(ui.world, "pointercancel", (e) => {
    pointers.delete(e.pointerId);
    start = null;
  });
  on(ui.world, "pointermove", (e) => {
    if (start && Math.hypot(e.clientX - start[1], e.clientY - start[2]) > 5)
      start = null;
  });
  on(ui.world, "pointerup", (e) => {
    pointers.delete(e.pointerId);
    const tap = start && e.pointerId === start[0];
    start = null;
    if (!tap || !drawing) return;
    const rect = ui.world.getBoundingClientRect();
    const ray = new THREE.Raycaster();
    ray.setFromCamera(
      new THREE.Vector2(
        (2 * (e.clientX - rect.left)) / rect.width - 1,
        1 - (2 * (e.clientY - rect.top)) / rect.height,
      ),
      camera,
    );
    const point = ray.intersectObject(built.terrain)[0]?.point;
    sketch.pick(
      point && Number.isFinite(measuredMeshHeightAt(terrain, point.x, -point.z))
        ? point
        : undefined,
    );
  });
  ui.toolbar.hidden = ui.tools.hidden = false;
  ui.surface.value = "none";
  ui.outlines.checked = ui.scan.checked = true;
  setDrawing(false);
  ui.source.textContent =
    pack.origin.crs +
    " · " +
    pack.origin.vdatum +
    ". Terrain is translucent with the scan visible. Deck corners snap to measured ground. Scan placement is a visual draft awaiting independent controls.";
  ui.alignment.textContent = compareScanToGround(cloud, terrain);
  ui.status.textContent =
    meta.display_points.toLocaleString() +
    " displayed points from " +
    meta.source_points.toLocaleString() +
    " iPhone LiDAR points.";
  updateLayers();
  view("yard");
  const observer = new ResizeObserver(resize);
  observer.observe(ui.stage);
  if (new URLSearchParams(location.search).get("study") === "v3")
    bindPropertyConcept({
      ui,
      scene,
      renderer,
      terrain,
      meta,
      pack,
      render,
      view,
      captureReference() {
        const visible = sketch.group.visible;
        try {
          sketch.group.visible = false;
          render();
          return renderer.domElement.toDataURL("image/png");
        } finally {
          sketch.group.visible = visible;
          render();
        }
      },
      getCamera: () => ({ camera, target: controls.target }),
      setCamera(pose, walking = false) {
        if (!camera?.isPerspectiveCamera || !ui.drawing.hidden) view("yard");
        if (walking) setDrawing(false);
        controls.enabled = !walking;
        const set = (vector, p) => vector.set(p[0], p[2], -p[1]);
        set(camera.position, pose.eye);
        set(camera.up, pose.up);
        set(controls.target, pose.target);
        camera.fov = pose.fovY;
        camera.near = pose.near;
        camera.far = pose.far;
        camera.lookAt(controls.target);
        camera.updateProjectionMatrix();
        render();
      },
      heightAt: (e, n) => measuredMeshHeightAt(terrain, e, n),
      checkScan(shifted) {
        cloud.updateMatrixWorld(true);
        const test = cloud.matrixWorld.clone();
        if (shifted)
          test.premultiply(new THREE.Matrix4().makeTranslation(0.5, 0, 0));
        scanGate = scanRegistrationCheck(
          cloud.geometry.attributes.position,
          test,
        );
        ui.scan.checked = scanGate.result === "display-aligned";
        updateLayers();
        return scanGate;
      },
      signal: events.signal,
    });
  return () => {
    events.abort();
    observer.disconnect();
    controls.dispose();
    scene.traverse((object) => {
      object.geometry?.dispose();
      object.material?.dispose?.();
    });
    renderer.dispose();
    urls.forEach((url) => URL.revokeObjectURL(url));
  };
}

let generation = 0,
  dispose;
async function openWorkspace(getBlob) {
  const current = ++generation;
  try {
    const blob = await getBlob();
    if (!blob || current !== generation) return;
    const data = await readWorkspace(blob);
    if (current !== generation) return;
    dispose?.();
    dispose = undefined;
    dispose = showWorkspace(data);
  } catch (error) {
    if (current === generation)
      ui.status.textContent = "Could not open workspace. " + error.message;
  }
}
ui.file.addEventListener("change", () => {
  const file = ui.file.files[0];
  ui.file.value = "";
  if (file) openWorkspace(() => file);
});
if (["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)) {
  openWorkspace(async () => {
    const response = await fetch("/__property/workspace", {
      cache: "no-store",
    });
    return response.ok &&
      response.headers.get("Content-Type")?.includes("application/octet-stream")
      ? response.blob()
      : null;
  });
}
