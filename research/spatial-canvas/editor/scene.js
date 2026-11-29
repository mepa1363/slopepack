import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFExporter } from "three/addons/exporters/GLTFExporter.js";
import { toThree, buildTerrain } from "../../../viewer/src/scene.ts";
import { house } from "./engine.js";
import fixture from "../fixtures.json";
const enu = (v) => [v.x, -v.z, v.y];
export const poses = Object.fromEntries(
  Object.entries(fixture.cameras).map(([name, p]) => [
    name,
    [p.eye, p.target, p.up],
  ]),
);
const paint = (color, other = {}) =>
  new THREE.MeshStandardMaterial({
    color,
    roughness: 0.9,
    side: THREE.DoubleSide,
    ...other,
  });
function box(size, position, color) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(...size), paint(color));
  m.position.set(...position);
  return m;
}
function line(points, color) {
  return new THREE.Line(
    new THREE.BufferGeometry().setFromPoints(points.map((p) => toThree(...p))),
    new THREE.LineBasicMaterial({ color }),
  );
}
function clear(group) {
  group.traverse((obj) => {
    obj.geometry?.dispose();
    obj.material?.dispose?.();
  });
  group.clear();
}
function planMesh(points, z, color) {
  const shape = new THREE.Shape(points.map((p) => new THREE.Vector2(...p)));
  const geo = new THREE.ShapeGeometry(shape);
  const pos = geo.getAttribute("position");
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i),
      y = pos.getY(i);
    pos.setXYZ(i, x, z(x, y), -y);
  }
  geo.computeVertexNormals();
  return new THREE.Mesh(geo, paint(color));
}
export function studio(canvas, site) {
  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: true,
    preserveDrawingBuffer: true,
  });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
  renderer.setClearColor(0xeceee5);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(
    fixture.vertical_fov_deg,
    1,
    0.08,
    150,
  );
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = false;
  controls.mouseButtons = {
    LEFT: THREE.MOUSE.PAN,
    MIDDLE: THREE.MOUSE.DOLLY,
    RIGHT: THREE.MOUSE.ROTATE,
  };
  controls.maxDistance = 68;
  const source = new THREE.Group(),
    proposals = new THREE.Group(),
    preview = new THREE.Group(),
    sketch = new THREE.Group(),
    extras = new THREE.Group();
  scene.add(
    source,
    proposals,
    preview,
    sketch,
    extras,
    new THREE.HemisphereLight(0xfffaf0, 0xb6c1a9, 2.2),
  );
  const sun = new THREE.DirectionalLight(0xffebc9, 2);
  sun.position.set(-10, 18, 7);
  scene.add(sun);
  const width = 49,
    height = 41,
    z = new Float32Array(width * height),
    status = new Uint8Array(z.length).fill(1);
  for (let i = 0; i < z.length; i++)
    z[i] = (-12 + (i % width) * 0.5) * site.slope;
  const terrain = buildTerrain({
    width,
    height,
    cell: 0.5,
    x0: -12,
    y0: 10,
    z,
    status,
    deriveStatus: status,
    slope: new Float32Array(z.length),
  });
  terrain.material.dispose();
  terrain.material = paint(0x879976);
  terrain.userData.surface = "terrain";
  source.add(terrain);
  const bottom = -10 * site.slope;
  const home = box([6, 4 - bottom, 6], [-7, (4 + bottom) / 2, -6], 0xe2dbca);
  home.userData.surface = "house";
  source.add(home);
  // Lines are cosmetic. Only these two solid meshes participate in surface hits.
  const rim = house.map(([x, y]) => [x, y, 4.01]);
  extras.add(line([...rim, rim[0]], 0x706a58));
  for (let x = -12; x <= 12; x += 2)
    extras.add(
      line(
        [
          [x, -10, x * site.slope + 0.007],
          [x, 10, x * site.slope + 0.007],
        ],
        0x9eaa8c,
      ),
    );
  for (let y = -10; y <= 10; y += 2)
    extras.add(
      line(
        [
          [-12, y, -12 * site.slope + 0.007],
          [12, y, 12 * site.slope + 0.007],
        ],
        0x9eaa8c,
      ),
    );
  const g = (x) => x * site.slope;
  function setBookmark(bookmark) {
    camera.position.copy(toThree(...bookmark.eye));
    camera.up.copy(toThree(...bookmark.up));
    camera.near = bookmark.near;
    camera.far = bookmark.far;
    camera.fov = bookmark.fovY;
    controls.target.copy(toThree(...bookmark.target));
    camera.lookAt(controls.target);
    controls.update();
    // OrbitControls nudges polar poses off-axis. Exports require the exact
    // bookmarked camera, including the orthogonal plan view.
    camera.position.copy(toThree(...bookmark.eye));
    camera.lookAt(controls.target);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
  }
  function setCamera(view) {
    const [eye, target, up] = poses[view];
    const z = view === "eye" ? Math.max(eye[2], g(eye[0]) + 1.65) : eye[2];
    camera.position.copy(toThree(eye[0], eye[1], z));
    camera.up.copy(toThree(...up));
    controls.target.copy(toThree(...target));
    camera.lookAt(controls.target);
    controls.update();
    camera.updateMatrixWorld();
  }
  function resize() {
    const { width: w, height: h } = canvas.getBoundingClientRect();
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(canvas);
  resize();
  setCamera("oblique");
  const caster = new THREE.Raycaster();
  function cast(x, y, meshes) {
    const b = canvas.getBoundingClientRect();
    caster.setFromCamera(
      {
        x: ((x - b.left) / b.width) * 2 - 1,
        y: 1 - ((y - b.top) / b.height) * 2,
      },
      camera,
    );
    return caster.intersectObjects(meshes, true)[0];
  }
  function hit(x, y) {
    const h = cast(x, y, [terrain, home]);
    if (!h) return null;
    const normal = h.face.normal
      .clone()
      .transformDirection(h.object.matrixWorld);
    return {
      enu: enu(h.point),
      surface: h.object.userData.surface,
      version: site.id,
      triangle: h.faceIndex,
      barycentric: h.barycoord.toArray(),
      normal: enu(normal),
      confidence: "synthetic",
    };
  }
  function screen(p) {
    const v = toThree(...p).project(camera),
      b = canvas.getBoundingClientRect();
    return [
      b.left + ((v.x + 1) * b.width) / 2,
      b.top + ((1 - v.y) * b.height) / 2,
    ];
  }
  function drawObject(o) {
    const group = new THREE.Group();
    group.name = o.id;
    group.userData = { id: o.id, kind: o.kind, material: o.material };
    const color =
      o.material === "cedar"
        ? 0xbf8255
        : o.material === "gravel"
          ? 0x938c76
          : 0xc8b99f;
    if (o.kind === "deck" || o.kind === "area") {
      const level = (x) =>
        o.kind === "deck" ? o.level : (o.gradeLevel ?? g(x) + 0.025);
      group.add(
        planMesh(o.points, level, o.kind === "deck" ? color : 0x568059),
      );
      const ring = o.points.map(([x, y]) => [x, y, level(x) + 0.008]);
      group.add(line([...ring, ring[0]], 0x5c513c));
      if (o.kind === "deck")
        for (const [x, y] of o.points) {
          const h = Math.max(0.02, o.level - g(x));
          group.add(box([0.1, h, 0.1], [x, g(x) + h / 2, -y], 0x926542));
        }
    } else if (o.kind === "path") {
      for (let i = 1; i < o.points.length; i++) {
        const a = o.points[i - 1],
          b = o.points[i],
          dx = b[0] - a[0],
          dy = b[1] - a[1],
          k = o.width / 2 / Math.hypot(dx, dy),
          nx = -dy * k,
          ny = dx * k;
        group.add(
          planMesh(
            [
              [a[0] + nx, a[1] + ny],
              [b[0] + nx, b[1] + ny],
              [b[0] - nx, b[1] - ny],
              [a[0] - nx, a[1] - ny],
            ],
            (x) => g(x) + 0.035,
            color,
          ),
        );
      }
    } else {
      const [x, y] = o.points[0],
        z = g(x);
      group.add(
        box([1.2, 0.12, 0.48], [x, z + 0.46, -y], 0xba8054),
        box([1.2, 0.35, 0.09], [x, z + 0.67, -y - 0.2], 0xba8054),
      );
      for (const e of [-0.47, 0.47])
        for (const n of [-0.16, 0.16])
          group.add(
            box([0.09, 0.42, 0.09], [x + e, z + 0.21, -y + n], 0x524b42),
          );
    }
    return group;
  }
  function ink(group, samples, color) {
    let run = [];
    let prev = null;
    function flush() {
      if (run.length > 1) group.add(line(run, color));
      run = [];
    }
    for (const s of samples) {
      if (prev !== s.hit?.surface) flush();
      if (s.hit) {
        const p = s.hit.enu;
        run.push(p.map((v, i) => v + 0.025 * s.hit.normal[i]));
      }
      prev = s.hit?.surface;
    }
    flush();
  }
  let appearance, appearancePromise;
  async function setAppearance(tier = "L2", options = {}) {
    appearancePromise ??= import("../../rd-v3/rendering/appearance.js").then(
      ({ createAppearance }) =>
        createAppearance({
          site,
          renderer,
          scene,
          terrain,
          home,
          extras,
          proposals,
          sun,
        }),
    ).catch(error=>{appearancePromise=null;throw error;});
    appearance = await appearancePromise;
    appearance.configure(tier, options);
    return appearance.info();
  }
  function rebuild(state) {
    clear(proposals);
    clear(sketch);
    for (const o of state.objects) proposals.add(drawObject(o));
    for (const stroke of state.strokes)
      if (["ink", "note", undefined].includes(stroke.interpretation))
        ink(sketch, stroke.samples, 0x9c4a1c);
    appearance?.styleProposals();
    scene.updateMatrixWorld(true);
  }
  let pendingFeedback = null,
    recording = false;
  const latencies = [];
  let last = null;
  const intervals = [];
  function draw(t) {
    if (canvas.getClientRects().length) {
      renderer.render(scene, camera);
      if (recording && last !== null) intervals.push(t - last);
      last = t;
      if (recording && pendingFeedback !== null) {
        latencies.push(performance.now() - pendingFeedback);
        pendingFeedback = null;
      }
    } else last = null;
  }
  renderer.setAnimationLoop(draw);
  function previewStroke(samples, when) {
    clear(preview);
    ink(preview, samples, 0xe47b30);
    if (when != null && pendingFeedback === null) pendingFeedback = when;
  }
  function selected(x, y) {
    let o = cast(x, y, proposals.children)?.object;
    while (o && !o.userData.id) o = o.parent;
    return o?.userData.id;
  }
  function thumbnail() {
    renderer.render(scene, camera);
    const c = document.createElement("canvas");
    c.width = 480;
    c.height = Math.round((c.width * canvas.height) / canvas.width);
    c.getContext("2d").drawImage(canvas, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", 0.83);
  }
  function exportGLTF() {
    const group = new THREE.Group();
    const baseMesh = source.clone(),
      design = proposals.clone();
    baseMesh.visible = true;
    design.visible = true;
    group.add(baseMesh, design);
    return new GLTFExporter().parseAsync(group, { binary: false });
  }
  return {
    renderer,
    scene,
    camera,
    setAppearance,
    setAnimationEnabled(enabled) {
      renderer.setAnimationLoop(enabled ? draw : null);
    },
    setBookmark,
    appearanceInfo: () => appearance?.info() ?? { quality: "legacy" },
    // These two roots contain the authoritative displayed baseline and proposals.
    geometryRoots: [source, proposals],
    async exportAppearanceGLTF() {
      const group = new THREE.Group();
      for (const root of [source, proposals, appearance?.layer, camera]) {
        if (root?.visible) group.add(root.clone());
      }
      if (sun.visible) {
        const light = sun.clone();
        const target = sun.target.getWorldPosition(new THREE.Vector3());
        sun.getWorldPosition(light.position);
        // Three uses a world-space target; KHR_lights_punctual uses local -Z.
        light.lookAt(target);
        light.target.position.set(0, 0, -1);
        light.add(light.target);
        const emitted = new THREE.Vector3(0, 0, -1).applyQuaternion(light.quaternion);
        if (emitted.distanceTo(target.sub(light.position).normalize()) > 1e-8)
          throw new Error("Exported sunlight direction differs from live renderer");
        group.add(light);
      }
      return new GLTFExporter().parseAsync(group, {
        binary: false,
        onlyVisible: true,
      });
    },
    controls,
    hit,
    screen,
    selected,
    startMetrics() {
      recording = true;
      latencies.length = 0;
      intervals.length = 0;
      last = null;
      pendingFeedback = null;
    },
    stopMetrics() {
      recording = false;
    },
    plane(x, y, height) {
      cast(x, y, []);
      const target = caster.ray.intersectPlane(
        new THREE.Plane(new THREE.Vector3(0, 1, 0), -height),
        new THREE.Vector3(),
      );
      return target ? enu(target) : null;
    },
    rebuild,
    setCamera,
    previewStroke,
    thumbnail,
    geometryThumbnail() {
      const visibility = scene.children.map((child) => [child, child.visible]);
      try {
        for (const [child] of visibility)
          child.visible =
            child.isLight ||
            [source, proposals, sketch, appearance?.layer].includes(child) ||
            (child === extras &&
              (!appearance || appearance.info().quality === "L1"));
        return thumbnail();
      } finally {
        for (const [child, visible] of visibility) child.visible = visible;
      }
    },
    exportGLTF,
    latencies,
    intervals,
    mode(m) {
      source.visible = m !== "splat";
      extras.visible =
        m !== "splat" && (!appearance || appearance.info().quality === "L1");
      if (appearance) appearance.layer.visible = m !== "splat";
      proposals.visible = m !== "splat";
      sketch.visible = m !== "splat";
    },
    cameraRecord: () => ({
      eye: enu(camera.position),
      target: enu(controls.target),
      up: enu(camera.up),
      viewMatrix: camera.matrixWorldInverse.toArray(),
      projection: camera.projectionMatrix.toArray(),
      fov: camera.fov,
      near: camera.near,
      far: camera.far,
      aspect: camera.aspect,
      width_px: canvas.width,
      height_px: canvas.height,
    }),
    info: () => ({ ...renderer.info.render, ...renderer.info.memory }),
  };
}
