import benchmark from "../benchmark.json";
import { base, validateObject } from "../../spatial-canvas/editor/engine.js";
import { studio } from "../../spatial-canvas/editor/scene.js";
import { contentHash } from "../identity.mjs";

const name = new URLSearchParams(location.search).get("site") ?? "moderate";
const data = benchmark.sites[name],
  site = base(name),
  canvas = document.querySelector("canvas");
const art = studio(canvas, site);
if (
  (await contentHash(data.site)) !== data.siteHash ||
  (await contentHash(data.revision)) !== data.revisionHash
)
  throw Error("Frozen identity mismatch");
for (const obj of data.revision.objects) validateObject(site, obj);
art.rebuild({ ...data.revision, strokes: [] });
async function geometryHash() {
  const signatures = [];
  art.scene.updateMatrixWorld(true);
  for (const root of art.geometryRoots)
    root.traverse((mesh) => {
      if (!mesh.isMesh) return;
      signatures.push({
        id: mesh.userData.surface ?? mesh.parent.userData.id,
        positions: Array.from(mesh.geometry.attributes.position.array),
        indices: mesh.geometry.index
          ? Array.from(mesh.geometry.index.array)
          : null,
        transform: mesh.matrixWorld.toArray(),
      });
    });
  return contentHash(signatures);
}
const baseline = await geometryHash();
async function configure(quality = "L2", cameraId = "orbit", options = {}) {
  const camera = data.cameras.find((c) => c.id === cameraId);
  if (!camera) throw Error("Unknown bookmark");
  art.setBookmark(camera);
  if (quality !== "legacy") await art.setAppearance(quality, options);
  art.renderer.render(art.scene, art.camera);
  if ((await geometryHash()) !== baseline) throw Error("Geometry drift");
  return art.appearanceInfo();
}
function captureInfo() {
  const gl = art.renderer.getContext(),
    debug = gl.getExtension("WEBGL_debug_renderer_info");
  return {
    camera: art.cameraRecord(),
    geometryHash: baseline,
    render: art.info(),
    gpu: debug
      ? gl.getParameter(debug.UNMASKED_RENDERER_WEBGL)
      : gl.getParameter(gl.RENDERER),
    jsHeapBytes: performance.memory?.usedJSHeapSize ?? null,
    resources: performance
      .getEntriesByType("resource")
      .map((r) => ({
        file: new URL(r.name).pathname.split("/").pop(),
        bytes: r.transferSize,
      })),
  };
}
window.lab = { art, data, configure, captureInfo, geometryHash };

// Move the same frozen camera through a +/-0.025 rad yaw arc in every trial.
// The studio's RAF already draws; this probe schedules the next pose and reads
// consecutive display callbacks. GPU query samples are optional on Chrome/Metal.
window.lab.measure = async function measure(frames = 48) {
  const gl = art.renderer.getContext(),
    ext = gl.getExtension("EXT_disjoint_timer_query_webgl2");
  const camera = art.camera,
    start = camera.position.clone();
  const offset = start.clone().sub(art.controls.target),
    up = camera.up.clone().normalize();
  const intervals = [],
    cpu = [],
    queries = [];
  const next = () => new Promise((resolve) => requestAnimationFrame(resolve));
  let last;
  // Stop the normal draw loop so exactly one render is submitted per frame.
  art.setAnimationEnabled(false);
  try {
    for (let i = 0; i < frames + 13; i++) {
      const timestamp = await next();
      camera.position
        .copy(offset)
        .applyAxisAngle(up, 0.025 * Math.sin(i * 0.09))
        .add(art.controls.target);
      camera.lookAt(art.controls.target);
      camera.updateMatrixWorld();
      if (i >= 13) intervals.push(timestamp - last);
      const q = ext && i >= 13 && i % 6 === 0 ? gl.createQuery() : null;
      if (q) gl.beginQuery(ext.TIME_ELAPSED_EXT, q);
      const began = performance.now();
      art.renderer.render(art.scene, camera);
      if (i >= 13) cpu.push(performance.now() - began);
      if (q) {
        gl.endQuery(ext.TIME_ELAPSED_EXT);
        queries.push(q);
      }
      last = timestamp;
    }
    // Drain only after sampling frame intervals.
    gl.finish();
    const disjoint = ext ? gl.getParameter(ext.GPU_DISJOINT_EXT) : null;
    const gpuMs = queries
      .filter(
        (q) => !disjoint && gl.getQueryParameter(q, gl.QUERY_RESULT_AVAILABLE),
      )
      .map((q) => gl.getQueryParameter(q, gl.QUERY_RESULT) / 1e6);
    return {
      intervalsMs: intervals,
      cpuSubmissionMs: cpu,
      gpuMs,
      disjoint,
      gpuExtension: !!ext,
    };
  } finally {
    queries.forEach((q) => gl.deleteQuery(q));
    camera.position.copy(start);
    camera.lookAt(art.controls.target);
    camera.updateMatrixWorld();
    art.setAnimationEnabled(true);
  }
};
window.lab.facadeCheck = async function facadeCheck(offset = 0) {
  const { verifyFacade } = await import("./registration.js");
  const result = verifyFacade(art, data, offset);
  if (result.mode === "mesh-only facade")
    await configure("L3", "eye-se", { facade: false });
  return result;
};
