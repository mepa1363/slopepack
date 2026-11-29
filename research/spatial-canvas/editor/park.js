import * as T from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import clip from "polygon-clipping";
import manifest from "../../calgary-fusion/scenes/nose/manifest.json";

const source = new URL(
  "../../calgary-fusion/scenes/nose/01-terrain.glb",
  import.meta.url,
);
const canvas = document.querySelector("#ground"),
  status = document.querySelector("#result");
const scene = new T.Scene(),
  camera = new T.PerspectiveCamera(42, 1, 0.1, 250);
const renderer = new T.WebGLRenderer({ canvas, antialias: true });
renderer.setClearColor(0xe6ece2);
renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
camera.position.set(38, 36, 46);
const controls = new OrbitControls(camera, canvas);
controls.target.set(0, 1, 0);
controls.update();
scene.add(new T.HemisphereLight(0xfffaed, 0xa8b6a2, 2.0));
const sun = new T.DirectionalLight(0xffedd4, 2.8);
sun.position.set(-16, 24, 8);
scene.add(sun);
let terrain,
  deck,
  triangles = [],
  selection = null;
function frame() {
  const w = canvas.clientWidth,
    h = canvas.clientHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  renderer.render(scene, camera);
}
new ResizeObserver(frame).observe(canvas);
controls.addEventListener("change", frame);
function clear() {
  if (deck) {
    scene.remove(deck);
    deck.geometry.dispose();
    deck.material.dispose();
    deck = null;
  }
  selection = null;
  document.querySelector("#metrics").replaceChildren();
  status.textContent = "Select a location on the mesh.";
  frame();
}
document.querySelector("#clear").onclick = clear;
const signedArea = (ring) =>
  ring.reduce((a, p, i) => {
    const q = ring[(i + 1) % ring.length];
    return a + (p[0] * q[1] - q[0] * p[1]) / 2;
  }, 0);
function preview(anchor) {
  clear();
  const [e, n] = anchor.enu;
  const footprint = [
    [e - 2, n - 1.5],
    [e + 2, n - 1.5],
    [e + 2, n + 1.5],
    [e - 2, n + 1.5],
  ];
  let area = 0,
    highest = -Infinity,
    intersected = 0;
  for (const tri of triangles) {
    if (
      tri.xmax < e - 2 ||
      tri.xmin > e + 2 ||
      tri.ymax < n - 1.5 ||
      tri.ymin > n + 1.5
    )
      continue;
    const overlap = clip.intersection([footprint], [tri.xy]);
    if (!overlap.length) continue;
    const [a, b, c] = tri.vertices;
    const normal = new T.Triangle(a, b, c).getNormal(new T.Vector3());
    if (Math.abs(normal.y) < 1e-8) continue;
    for (const [ring] of overlap) {
      area += Math.abs(signedArea(ring));
      for (const [x, y] of ring) {
        const z =
          a.y - (normal.x * (x - a.x) + normal.z * (-y - a.z)) / normal.y;
        highest = Math.max(highest, z);
      }
    }
    intersected++;
  }
  selection = {
    anchor,
    footprint,
    coveredAreaM2: area,
    intersected,
    provenance: manifest.origin,
    sourceSHA256: manifest.full_scene_exports["01-terrain"].sha256,
    verifiedOnSite: false,
  };
  if (Math.abs(area - 12) > 1e-6) {
    status.textContent =
      "Preview withheld. Part of the footprint lacks terrain support.";
  } else {
    const underside = highest + 0.3,
      top = underside + 0.12;
    selection.topCGVD2013M = manifest.origin.h + top;
    selection.minimumMeshClearanceM = 0.3;
    deck = new T.Mesh(
      new T.BoxGeometry(4, 0.12, 3),
      new T.MeshStandardMaterial({ color: 0xbd784f, roughness: 0.9 }),
    );
    deck.position.set(e, underside + 0.06, -n);
    scene.add(deck);
    status.textContent = "Full footprint supported by this terrain mesh.";
  }
  const metrics = document.querySelector("#metrics");
  for (const [name, value] of [
    ["Covered area", area.toFixed(2) + " / 12 m²"],
    ["Terrain triangles", String(intersected)],
    ["Ground at click", (manifest.origin.h + anchor.enu[2]).toFixed(3) + " m"],
    ...(deck
      ? [
          ["Deck top", selection.topCGVD2013M.toFixed(3) + " m"],
          ["Minimum underside gap", "0.30 m"],
        ]
      : []),
  ]) {
    const dt = document.createElement("dt"),
      dd = document.createElement("dd");
    dt.textContent = name;
    dd.textContent = value;
    metrics.append(dt, dd);
  }
  frame();
}
let press;
canvas.addEventListener("pointerdown", (ev) => {
  press = [ev.clientX, ev.clientY];
});
canvas.addEventListener("pointercancel", () => {
  press = null;
});
canvas.addEventListener("pointerup", (ev) => {
  if (
    !press ||
    !terrain ||
    Math.hypot(ev.clientX - press[0], ev.clientY - press[1]) > 5
  )
    return;
  press = null;
  const box = canvas.getBoundingClientRect(),
    ray = new T.Raycaster();
  ray.setFromCamera(
    new T.Vector2(
      (2 * (ev.clientX - box.x)) / box.width - 1,
      1 - (2 * (ev.clientY - box.y)) / box.height,
    ),
    camera,
  );
  const hit = ray.intersectObject(terrain, true)[0];
  if (!hit) {
    clear();
    status.textContent = "No source terrain at this location.";
    return;
  }
  const p = hit.point;
  preview({
    enu: [p.x, -p.z, p.y],
    mesh: hit.object.name,
    face: hit.faceIndex,
    barycentric: hit.barycoord.toArray(),
  });
});
async function load() {
  const response = await fetch(source);
  if (!response.ok) throw Error("Terrain unavailable");
  const bytes = await response.arrayBuffer();
  const hash = Array.from(
    new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
    (v) => v.toString(16).padStart(2, "0"),
  ).join("");
  if (hash !== manifest.full_scene_exports["01-terrain"].sha256)
    throw Error("Terrain digest mismatch");
  terrain = (await new GLTFLoader().parseAsync(bytes, "")).scene;
  scene.add(terrain);
  terrain.updateMatrixWorld(true);
  terrain.traverse((mesh) => {
    if (!mesh.isMesh) return;
    const geom = mesh.geometry,
      idx = geom.index,
      positions = geom.attributes.position;
    const colors = [];
    for (let i = 0; i < positions.count; i++) {
      const h = positions.getY(i);
      const color = new T.Color(0x697d4c).lerp(
        new T.Color(0xd1d3a0),
        T.MathUtils.clamp(h / 3, 0, 1),
      );
      colors.push(color.r, color.g, color.b);
    }
    // Keep loaded source arrays immutable; color and wire overlays are display derivatives.
    mesh.geometry = geom.clone();
    mesh.geometry.computeVertexNormals();
    mesh.geometry.setAttribute(
      "color",
      new T.Float32BufferAttribute(colors, 3),
    );
    mesh.material = new T.MeshStandardMaterial({
      vertexColors: true,
      side: T.DoubleSide,
    });
    for (let i = 0; i < (idx?.count ?? positions.count); i += 3) {
      const vertices = [0, 1, 2].map((k) =>
        new T.Vector3()
          .fromBufferAttribute(positions, idx ? idx.getX(i + k) : i + k)
          .applyMatrix4(mesh.matrixWorld),
      );
      const xy = vertices.map((v) => [v.x, -v.z]),
        xs = xy.map((p) => p[0]),
        ys = xy.map((p) => p[1]);
      triangles.push({
        vertices,
        xy,
        xmin: Math.min(...xs),
        xmax: Math.max(...xs),
        ymin: Math.min(...ys),
        ymax: Math.max(...ys),
      });
    }
  });
  const mesh = terrain.getObjectByProperty("isMesh", true);
  const wire = new T.LineSegments(
    new T.WireframeGeometry(mesh.geometry),
    new T.LineBasicMaterial({
      color: 0x374e37,
      transparent: true,
      opacity: 0.13,
    }),
  );
  wire.matrixAutoUpdate = false;
  wire.matrix.copy(mesh.matrixWorld);
  scene.add(wire);
  clear();
  window.parkTrial = {
    digest: hash,
    triangles: triangles.length,
    selection: () => structuredClone(selection),
    screen(x, y, z) {
      const p = new T.Vector3(x, z, -y).project(camera),
        rect = canvas.getBoundingClientRect();
      return [
        rect.x + ((p.x + 1) * rect.width) / 2,
        rect.y + ((1 - p.y) * rect.height) / 2,
      ];
    },
  };
}
load().catch((err) => {
  status.textContent = "Preview unavailable. " + err.message;
});
