// One glTF transport, one camera and light setup across adapters.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { solarPosition } from "./solar.mjs";
const mode = new URL(location.href).searchParams.get("mode");
const gpu = mode !== "webgl-r170";
const pt = mode === "pathtrace";
const useLawn = mode.includes("lawn");
const renderer = gpu
  ? new THREE.WebGPURenderer({
      antialias: true,
      forceWebGL: mode.includes("fallback"),
    })
  : new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setSize(innerWidth, innerHeight);
document.body.append(renderer.domElement);
if (gpu) await renderer.init();
const data = await fetch("./case.json").then((r) => r.json());
const model = (await new GLTFLoader().loadAsync("yard.gltf")).scene;
const scene = new THREE.Scene();
const skip = [];
model.traverse((mesh) => {
  if (mesh.isLine || mesh.isPoints || mesh.isCamera || mesh.isLight)
    skip.push(mesh);
});
skip.forEach((o) => o.removeFromParent());
const grass = useLawn
  ? (await import("./lawn.mjs")).createParkLawnMaterial()
  : null;
let applied = 0;
model.traverse((obj) => {
  if (grass && obj.userData.surface === "terrain") {
    obj.material = grass;
    applied++;
  }
});
if (useLawn && applied !== 1)
  throw Error("Lawn shader needs one authoritative terrain mesh");
scene.add(model);
scene.background = new THREE.Color(0xcadbec);
const sun = new THREE.DirectionalLight(0xfff1dc, 2.1);
const [e, n, u] = solarPosition(data.lighting.instant, 51.05, -114.07).enu;
sun.position.set(e, u, -n).multiplyScalar(15);
const hemisphere = new THREE.HemisphereLight(0xffffff, 0xc3b09f, 1.15);
scene.add(sun, hemisphere);
if (data.appearanceLight) {
  const light = data.appearanceLight;
  const sky = await new THREE.TextureLoader().loadAsync("sky.png");
  sky.colorSpace = THREE.SRGBColorSpace;
  sky.mapping = THREE.EquirectangularReflectionMapping;
  scene.background = sky;
  if (pt) {
    // The importance sampler expects a CPU-readable linear environment buffer.
    const canvas = document.createElement("canvas");
    canvas.width = sky.image.width;
    canvas.height = sky.image.height;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(sky.image, 0, 0);
    const rgba = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    const linear = Float32Array.from(rgba, (byte, i) => {
      const v = byte / 255;
      return i % 4 === 3
        ? v
        : v <= 0.04045
          ? v / 12.92
          : ((v + 0.055) / 1.055) ** 2.4;
    });
    const env = new THREE.DataTexture(
      linear,
      canvas.width,
      canvas.height,
      THREE.RGBAFormat,
      THREE.FloatType,
    );
    env.flipY = true;
    env.mapping = THREE.EquirectangularReflectionMapping;
    env.needsUpdate = true;
    scene.environment = env;
    scene.background = env;
  }
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  hemisphere.color.fromArray(light.sky);
  hemisphere.groundColor.fromArray(light.ground);
  hemisphere.intensity = light.hemiIntensity;
  sun.color.fromArray(light.sunColor);
  sun.intensity = light.sunIntensity;
  sun.position.set(e, u, -n).multiplyScalar(32);
  sun.castShadow = true;
  Object.assign(sun.shadow.camera, {
    left: -16,
    right: 16,
    top: 16,
    bottom: -16,
    near: 0.1,
    far: 70,
  });
  sun.shadow.camera.updateProjectionMatrix();
  sun.shadow.mapSize.set(1024, 1024);
  renderer.shadowMap.enabled = true;
  model.traverse((mesh) => {
    if (mesh.isMesh) {
      mesh.castShadow = true;
      mesh.receiveShadow = true;
    }
  });
}
const c = data.camera;
const camera = new THREE.PerspectiveCamera(
  c.fovY,
  innerWidth / innerHeight,
  c.near,
  c.far,
);
const enu = ([x, y, z]) => new THREE.Vector3(x, z, -y);
camera.position.copy(enu(c.eye));
camera.up.copy(enu(c.up));
camera.lookAt(enu(c.target));
camera.updateMatrixWorld();
model.updateMatrixWorld(true);
const bytes = [];
const v = new THREE.Vector3();
let triangles = 0;
model.traverse((o) => {
  if (!o.isMesh) return;
  const g = o.geometry;
  const a = g.attributes.position;
  for (let i = 0; i < a.count; i++)
    bytes.push(
      ...v.fromBufferAttribute(a, i).applyMatrix4(o.matrixWorld).toArray(),
    );
  const indices = g.index
    ? Array.from(g.index.array)
    : Array.from({ length: a.count }, (_, i) => i);
  bytes.push(...indices);
  if (o.isInstancedMesh) bytes.push(...o.instanceMatrix.array);
  triangles += (indices.length / 3) * (o.isInstancedMesh ? o.count : 1);
});
const geometryHash = Array.from(
  new Uint8Array(
    await crypto.subtle.digest("SHA-256", new Float64Array(bytes).buffer),
  ),
  (b) => b.toString(16).padStart(2, "0"),
).join("");
let tracer = null;
if (pt) {
  const { WebGPUPathTracer } = await import("./tracer.mjs");
  tracer = new WebGPUPathTracer(renderer);
  tracer.renderDelay = 0;
  tracer.fadeDuration = 0;
  tracer.dynamicLowRes = false;
  tracer.minSamples = 0;
  tracer.maxSamples = 12;
  await tracer.setScene(scene, camera);
}
const draw = () =>
  tracer ? tracer.renderSample() : renderer.render(scene, camera);
const next = () => new Promise((resolve) => requestAnimationFrame(resolve));
async function run() {
  const start = performance.now();
  const samples = [];
  let last = null;
  let counts = null;
  if (pt) {
    for (let i = 0; i < 512; i++) {
      await next();
      draw();
      if (i % 4 === 0) {
        counts = await tracer.getSampleCountsAsync();
        if (counts.min >= 12) break;
      }
    }
    if (!counts || counts.min < 12)
      throw Error(
        "Path tracer sample target missed: " + JSON.stringify(counts),
      );
  } else {
    for (let i = 0; i < 30 + 91; i++) {
      const time = await next();
      draw();
      if (i >= 31) samples.push(time - last);
      last = time;
    }
  }
  const durationMs = performance.now() - start;
  const deviceMs = [];
  if (!pt && THREE.GPUTimer && gpu) {
    const timer = new THREE.GPUTimer(renderer);
    for (let i = 0; i < 8; i++) {
      timer.begin();
      draw();
      deviceMs.push((await timer.end())?.delta ?? null);
    }
  }
  const gl = gpu ? renderer.backend.gl : renderer.getContext();
  const dbg = gl?.getExtension("WEBGL_debug_renderer_info");
  const adapter = renderer.backend?.device?.adapterInfo;
  const heap = performance.memory;
  return {
    mode,
    threeRevision: THREE.REVISION,
    actualBackend:
      gpu && renderer.backend.isWebGPUBackend ? "WebGPU" : "WebGL2",
    adapter: adapter
      ? { vendor: adapter.vendor, architecture: adapter.architecture }
      : dbg
        ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL)
        : null,
    camera: c,
    projection: camera.projectionMatrix.toArray(),
    view: camera.matrixWorldInverse.toArray(),
    siteHash: data.siteHash,
    revisionHash: data.revisionHash,
    geometryHash,
    triangles,
    viewport: [innerWidth, innerHeight],
    gpuPassMs: deviceMs,
    rafIntervalsMs: samples,
    durationMs,
    counts,
    jsHeapBytes: heap?.usedJSHeapSize ?? null,
    transferBytes: performance
      .getEntriesByType("resource")
      .reduce((sum, r) => sum + r.transferSize, 0),
    timeOriginToUsableMs: window.usableMs,
    actualLightEnu: [e, n, u],
  };
}
await next();
draw();
await next();
window.usableMs = performance.now();
window.runTrial = run;
