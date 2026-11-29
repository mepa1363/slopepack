import * as T from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { makeAppearance, attribution } from "./editor-layer.js";
import fixture from "../fixtures.json";
import registration from "./assets/registration.json";

export async function runNative() {
  const start = performance.now(),
    host = document.querySelector("#view");
  const renderer = new T.WebGLRenderer({
    antialias: false,
    preserveDrawingBuffer: true,
  });
  const scene = new T.Scene();
  scene.background = new T.Color("#bcc9c5");
  host.append(renderer.domElement);
  const camera = new T.PerspectiveCamera(
    fixture.vertical_fov_deg,
    1,
    0.05,
    160,
  );
  const orbit = new OrbitControls(camera, renderer.domElement);
  const baseline = new T.Group(),
    proposals = new T.Group(),
    slope = fixture.slope_dz_de.moderate;
  scene.add(baseline, proposals, new T.HemisphereLight(0xffffff, 0x697560, 2));
  const sun = new T.DirectionalLight(0xffeccf, 2);
  sun.position.set(-10, 25, 16);
  scene.add(sun);
  const toWorld = ([e, n, z]) => new T.Vector3(e, z, -n);
  const terrain = new T.PlaneGeometry(24, 20, 24, 20);
  for (let i = 0; i < terrain.attributes.position.count; i++) {
    const p = terrain.attributes.position;
    const x = p.getX(i),
      y = p.getY(i);
    p.setXYZ(i, x, slope * x, -y);
  }
  terrain.computeVertexNormals();
  baseline.add(
    new T.Mesh(
      terrain,
      new T.MeshLambertMaterial({ color: 0x839b6e, side: T.DoubleSide }),
    ),
  );
  function box(parent, size, pos, col) {
    const mesh = new T.Mesh(
      new T.BoxGeometry(...size),
      new T.MeshLambertMaterial({ color: col }),
    );
    mesh.position.copy(toWorld(pos));
    parent.add(mesh);
    return mesh;
  }
  box(baseline, [6, 5.3, 6], [-7, 6, 1.35], 0xcab79e);
  box(proposals, [4, 0.18, 3], [2, -1.5, 0.81], 0xb47e4e);
  for (const [e, n] of [
    [1, -2],
    [2.7, -2],
  ]) {
    box(proposals, [0.7, 0.55, 0.7], [e, n, 1.175], 0xeee0c6);
    box(proposals, [0.7, 0.55, 0.12], [e, n + 0.3, 1.65], 0x32554a);
  }
  const route = fixture.path.centreline;
  for (let i = 1; i < route.length; i++) {
    const a = route[i - 1],
      b = route[i];
    const dx = b[0] - a[0],
      dy = b[1] - a[1],
      length = Math.hypot(dx, dy),
      w = fixture.path.width_m / 2;
    const pts = [];
    for (const [p, side] of [
      [a, -1],
      [b, -1],
      [a, 1],
      [a, 1],
      [b, -1],
      [b, 1],
    ]) {
      const e = p[0] - ((side * dy) / length) * w,
        n = p[1] + ((side * dx) / length) * w;
      pts.push(e, slope * e + 0.025, -n);
    }
    const geo = new T.BufferGeometry();
    geo.setAttribute("position", new T.Float32BufferAttribute(pts, 3));
    geo.computeVertexNormals();
    proposals.add(
      new T.Mesh(
        geo,
        new T.MeshLambertMaterial({ color: 0xccbe9e, side: T.DoubleSide }),
      ),
    );
  }
  function baseHash() {
    baseline.updateWorldMatrix(true, true);
    return JSON.stringify(
      baseline.children.map((o) => ({
        id: o.uuid,
        local: o.matrix.elements,
        world: o.matrixWorld.elements,
        attributes: Object.fromEntries(
          Object.entries(o.geometry.attributes).map(([key, v]) => [
            key,
            Array.from(v.array),
          ]),
        ),
        triangles: o.geometry.index ? Array.from(o.geometry.index.array) : null,
        material: o.material.toJSON(),
      })),
    );
  }
  const before = baseHash();
  const layers = await makeAppearance({ THREE: T, scene, renderer, slope });
  function pose(name) {
    const bookmark = fixture.cameras[name];
    camera.position.copy(toWorld(bookmark.eye));
    camera.up.copy(toWorld(bookmark.up));
    orbit.target.copy(toWorld(bookmark.target));
    orbit.update();
  }
  const poseSelector = document.querySelector("#pose"),
    modeSelector = document.querySelector("#mode");
  poseSelector.onchange = () => pose(poseSelector.value);
  function mode(name) {
    const chosen = layers.setMode(name);
    baseline.visible = chosen.mode !== "splat";
    proposals.visible = chosen.mode === "proposed" || chosen.mode === "clipped";
    document.querySelector("#status").textContent =
      chosen.reason ??
      {
        points: "Simulated LAS classes · cyan ground / gold roof",
        splat: "Captured plant + synthetic roof and ground · gaps visible",
        hybrid: "Captured plant and metric base",
        proposed: "Level 4 × 3 m deck, terrain path and seating",
        clipped:
          "Ground splats clipped along the proposed path · synthetic trial",
        mesh: "Authoritative synthetic terrain and house",
      }[chosen.mode];
    return chosen;
  }
  modeSelector.onchange = () => mode(modeSelector.value);
  mode("mesh");
  pose("oblique");
  document.querySelector("#credit").textContent =
    attribution + " · Synthetic site and registration controls";
  function resize() {
    renderer.setSize(host.clientWidth, host.clientHeight);
    camera.aspect = host.clientWidth / host.clientHeight;
    camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(host);
  resize();
  renderer.setAnimationLoop(() => renderer.render(scene, camera));
  const gl = renderer.getContext(),
    info = gl.getExtension("WEBGL_debug_renderer_info");
  window.studyResult = {
    splatCount: layers.splatCount,
    pointCount: layers.pointCount,
    readyMs: performance.now() - start,
    gpu: info
      ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL)
      : gl.getParameter(gl.RENDERER),
  };
  window.nativeStudy = {
    setMode(name) {
      modeSelector.value = name;
      return mode(name);
    },
    allocation: () =>
      gl.getExtension("GMAN_webgl_memory")?.getMemoryInfo().memory ?? null,
    setPose(name) {
      poseSelector.value = name;
      pose(name);
    },
    projectedChecks(name) {
      pose(name);
      camera.updateMatrixWorld();
      const bounds = renderer.domElement.getBoundingClientRect();
      const matrix = new T.Matrix4().set(...registration.matrix.flat());
      return registration.test_indices.map((i) => {
        const est = new T.Vector3(...registration.source_controls[i])
          .applyMatrix4(matrix)
          .toArray();
        const u = toWorld(est).project(camera),
          v = toWorld(registration.target_controls[i]).project(camera);
        return Math.hypot(
          ((u.x - v.x) * bounds.width) / 2,
          ((u.y - v.y) * bounds.height) / 2,
        );
      });
    },
    async conditioning(kind) {
      pose("oblique");
      mode(
        kind === "clipped"
          ? "clipped"
          : kind === "hybrid"
            ? "proposed"
            : "mesh",
      );
      proposals.visible = true;
      // Allow asynchronous Spark sorting to settle at this camera.
      for (let i = 0; i < 12; i++) await new Promise(requestAnimationFrame);
      if (kind === "mask") {
        const objects = [...baseline.children, ...proposals.children];
        const prev = objects.map((x) => x.material);
        const black = new T.MeshBasicMaterial({ color: 0, side: T.DoubleSide });
        const white = new T.MeshBasicMaterial({
          color: 0xffffff,
          side: T.DoubleSide,
        });
        const bg = scene.background;
        scene.background = new T.Color(0);
        for (const o of baseline.children) o.material = black;
        for (const o of proposals.children) o.material = white;
        renderer.render(scene, camera);
        const bytes = renderer.domElement.toDataURL("image/png");
        objects.forEach((o, i) => (o.material = prev[i]));
        scene.background = bg;
        black.dispose();
        white.dispose();
        return bytes;
      }
      renderer.render(scene, camera);
      return renderer.domElement.toDataURL("image/png");
    },
    isUnchanged: () => baseHash() === before,
    async timing() {
      let last = performance.now();
      const durations = [];
      for (let i = 0; i < 40; i++) {
        const angle = 0.004 * (i < 20 ? 1 : -1),
          d = camera.position.clone().sub(orbit.target);
        d.applyAxisAngle(new T.Vector3(0, 1, 0), angle);
        camera.position.copy(orbit.target).add(d);
        camera.lookAt(orbit.target);
        await new Promise(requestAnimationFrame);
        const t = performance.now();
        durations.push(t - last);
        last = t;
      }
      const sorted = durations.slice().sort((a, b) => a - b);
      return {
        frames: 40,
        fps: 40000 / durations.reduce((a, b) => a + b),
        p95_ms: sorted[37],
        geometries: renderer.info.memory.geometries,
        textures: renderer.info.memory.textures,
        gpu_bytes: null,
      };
    },
  };
}
