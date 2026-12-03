// M0-05 bake-off runner. Open bakeoff.html?renderer=webgpu|webgl&seconds=10 on the device under
// test. The page orbits for `seconds`, records every frame interval, and shows the result as JSON
// (and POSTs it to /result when served by `measure_perf.py --serve`). It records what was measured;
// whether that passes a budget is decided on the host, not here.
import * as THREE from "three";
import { RenderPipeline } from "three/webgpu";
import { builtinAOContext, mrt, normalView, pass, screenUV } from "three/tsl";
import { ao } from "three/examples/jsm/tsl/display/GTAONode.js";
import { createRenderer } from "../render/adapter";
import { TIERS } from "../render/tiers";
import { windUniforms } from "../render/wind-node";
import {
  GRASS_BLADES, PLANTS, SHADOW_MAP, SPECIES, TERRAIN_CELLS, buildGrass, buildHouse, buildPlants, buildSun,
  buildTerrain, buildYardGrass, groundHeight,
} from "./scene";

type Requested = "webgpu" | "webgl";

interface BakeoffResult {
  requested: Requested;
  backend: "webgpu" | "webgl2";
  seconds: number;
  frames: number;
  fps: number;
  frameMsP50: number;
  frameMsP95: number;
  drawCalls: number;
  triangles: number;
  geometries: number;
  textures: number;
  heapMB: number | null;
  /** Sum of geometry bytes, the shadow map and the render targets. An estimate, not a reading. */
  estimatedGpuMB: number;
  gpu: string | null;
  userAgent: string;
  maxTouchPoints: number;
  webdriver: boolean;
  secureContext: boolean;
  devicePixelRatio: number;
  pixelRatio: number;
  drawingBuffer: [number, number];
  viewport: [number, number];
  scene: { terrainCells: number; plants: number; species: number; grassBlades: number; grass: "yard" | "synthetic"; grassRadiusM: number | null; shadowMap: number; gtao: boolean };
}

declare global {
  interface Window {
    __bakeoff?: { ready: boolean; done: boolean; error?: string; result?: BakeoffResult };
  }
}

// An empty run reports zeros; the host marks it unknown (too few frames), it never invents a number.
const percentile = (values: number[], pct: number): number => {
  if (values.length === 0) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.max(1, Math.ceil((pct / 100) * sorted.length)) - 1];
};

async function gpuName(backend: "webgpu" | "webgl2", gl: WebGL2RenderingContext | null): Promise<string | null> {
  try {
    if (backend === "webgpu") {
      const adapter = await (navigator as unknown as { gpu: { requestAdapter(): Promise<{ info?: { vendor: string; architecture: string; description: string } } | null> } }).gpu.requestAdapter();
      const info = adapter?.info;
      return (info ? [info.vendor, info.architecture, info.description].filter(Boolean).join(" ") : "") || null;
    }
    const ext = gl?.getExtension("WEBGL_debug_renderer_info");
    return (ext && gl ? String(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL)) : "") || null;
  } catch {
    return null;
  }
}

/**
 * A rough GPU footprint: every geometry's buffers once, instance matrices, the shadow map, and
 * six drawing-buffer-sized targets for the colour, depth and ambient-occlusion passes. It is an
 * estimate for comparing backends on one scene, not a reading of the device's memory.
 */
function estimateGpuMB(scene: THREE.Scene, canvas: HTMLCanvasElement): number {
  const seen = new Set<THREE.BufferGeometry>();
  let bytes = 0;
  scene.traverse(object => {
    const mesh = object as THREE.Mesh;
    if (mesh.geometry && !seen.has(mesh.geometry)) {
      seen.add(mesh.geometry);
      for (const attribute of Object.values(mesh.geometry.attributes)) bytes += (attribute.array as ArrayLike<number> & { byteLength: number }).byteLength;
      if (mesh.geometry.index) bytes += (mesh.geometry.index.array as { byteLength: number }).byteLength;
    }
    const instanced = object as THREE.InstancedMesh;
    if (instanced.isInstancedMesh) bytes += instanced.instanceMatrix.array.byteLength;
  });
  bytes += SHADOW_MAP * SHADOW_MAP * 4;
  bytes += canvas.width * canvas.height * 4 * 6;
  return Math.round((bytes / 1048576) * 10) / 10;
}

async function run(): Promise<void> {
  const params = new URLSearchParams(location.search);
  const requested: Requested = params.get("renderer") === "webgl" ? "webgl" : "webgpu";
  const asked = Number(params.get("seconds") ?? 10);
  const seconds = Number.isFinite(asked) ? Math.max(1, asked) : 10;
  const token = params.get("token");
  // grass=yard draws the real M5-04 grass: the medium tier's cap (50,000) over an all-lawn disk of r metres.
  const yardGrass = params.get("grass") === "yard";
  const askedBlades = Number(params.get("blades") ?? (yardGrass ? TIERS.medium.grassBlades : GRASS_BLADES));
  const blades = Number.isFinite(askedBlades) && askedBlades > 0 ? Math.floor(askedBlades) : GRASS_BLADES;
  const askedRadius = Number(params.get("r") ?? 15);
  const radius = Number.isFinite(askedRadius) && askedRadius > 0 ? askedRadius : 15;
  const card = document.getElementById("card") as HTMLElement;
  const canvas = document.getElementById("c") as HTMLCanvasElement;
  window.__bakeoff = { ready: false, done: false };

  const adapter = await createRenderer(canvas, { choice: requested === "webgl" ? "webgl" : "auto", clearColor: 0xe7ebe3 });
  const renderer = adapter.renderer;
  renderer.shadowMap.enabled = true;

  const scene = new THREE.Scene();
  const yard = yardGrass ? buildYardGrass(blades, radius) : null;
  scene.add(new THREE.HemisphereLight(0xdfe9ff, 0x556b3f, 0.9), buildSun(), buildTerrain(), buildHouse(), buildPlants(), yard ? yard.mesh : buildGrass(blades));
  const camera = new THREE.PerspectiveCamera(42, 1, 0.5, 400);

  // GTAO: a normal + depth pre-pass, then the scene pass lit with the occlusion.
  const prePass = pass(scene, camera);
  prePass.setMRT(mrt({ output: normalView }));
  const occlusion = ao(prePass.getTextureNode("depth"), prePass.getTextureNode(), camera);
  const scenePass = pass(scene, camera);
  scenePass.contextNode = builtinAOContext(occlusion.getTextureNode().sample(screenUV).r);
  const pipeline = new RenderPipeline(renderer);
  pipeline.outputNode = scenePass;

  const resize = () => {
    adapter.setSize(canvas.clientWidth, canvas.clientHeight);
    camera.aspect = canvas.clientWidth / canvas.clientHeight;
    camera.updateProjectionMatrix();
  };
  resize();
  addEventListener("resize", resize);

  const target = new THREE.Vector3(0, groundHeight(0, -4) + 2, -4);
  const place = (t: number) => {
    const angle = t * 0.3;
    camera.position.set(Math.sin(angle) * 42, 18 + groundHeight(0, 0), Math.cos(angle) * 42 - 4);
    camera.lookAt(target);
  };

  card.textContent = `Warming up (${requested})…`;
  place(0);
  for (let i = 0; i < 5; i++) { pipeline.render(); await new Promise(r => requestAnimationFrame(r)); } // compile shaders first
  window.__bakeoff.ready = true;
  card.textContent = `Measuring ${seconds} s (${requested})…`;

  const intervals: number[] = [];
  const start = performance.now();
  let last = start;
  await new Promise<void>(resolve => {
    const frame = (now: number) => {
      intervals.push(now - last);
      last = now;
      place((now - start) / 1000);
      windUniforms.time.value = now - start; // the loop's wind clock, here every frame
      pipeline.render();
      if (now - start < seconds * 1000) requestAnimationFrame(frame); else resolve();
    };
    requestAnimationFrame(frame);
  });
  intervals.shift(); // the first interval includes the wait for the first frame

  const info = renderer.info;
  const total = intervals.reduce((a, b) => a + b, 0);
  const heap = (performance as unknown as { memory?: { usedJSHeapSize: number } }).memory?.usedJSHeapSize;
  const gl = adapter.backend === "webgl2" ? (renderer.getContext() as WebGL2RenderingContext) : null;
  const result: BakeoffResult = {
    requested,
    backend: adapter.backend,
    seconds,
    frames: intervals.length,
    fps: total > 0 ? Math.round((intervals.length / (total / 1000)) * 100) / 100 : 0,
    frameMsP50: Math.round(percentile(intervals, 50) * 100) / 100,
    frameMsP95: Math.round(percentile(intervals, 95) * 100) / 100,
    drawCalls: info.render.drawCalls ?? info.render.calls,
    triangles: info.render.triangles,
    geometries: info.memory.geometries,
    textures: info.memory.textures,
    heapMB: heap === undefined ? null : Math.round(heap / 1048576),
    estimatedGpuMB: estimateGpuMB(scene, canvas),
    gpu: await gpuName(adapter.backend, gl),
    userAgent: navigator.userAgent,
    maxTouchPoints: navigator.maxTouchPoints,
    webdriver: navigator.webdriver === true,
    secureContext: window.isSecureContext,
    devicePixelRatio: devicePixelRatio,
    pixelRatio: renderer.getPixelRatio(),
    drawingBuffer: [canvas.width, canvas.height],
    viewport: [innerWidth, innerHeight],
    scene: { terrainCells: TERRAIN_CELLS, plants: PLANTS, species: SPECIES, grassBlades: yard ? yard.placed : blades, grass: yardGrass ? "yard" : "synthetic", grassRadiusM: yardGrass ? radius : null, shadowMap: SHADOW_MAP, gtao: true },
  };
  window.__bakeoff = { ready: true, done: true, result };
  const json = JSON.stringify(result, null, 2);
  card.replaceChildren();
  const heading = document.createElement("strong");
  heading.textContent = `Done: ${result.backend}, ${result.fps} fps, p95 ${result.frameMsP95} ms`;
  const copy = document.createElement("button");
  copy.textContent = "Copy result";
  const pre = document.createElement("textarea");
  pre.readOnly = true;
  pre.rows = 8;
  pre.style.width = "100%";
  pre.value = json;
  // The clipboard needs a secure context; the text box below can always be selected by hand.
  copy.onclick = () => { pre.select(); void navigator.clipboard?.writeText(json); };
  card.append(heading, " ", copy, pre);
  void fetch(token ? `result?token=${encodeURIComponent(token)}` : "result", { method: "POST", headers: { "content-type": "application/json" }, body: json }).catch(() => {});
}

run().catch(error => {
  console.error(error);
  window.__bakeoff = { ready: false, done: true, error: String(error) };
  const card = document.getElementById("card");
  if (card) card.textContent = `Failed: ${error}`;
});
