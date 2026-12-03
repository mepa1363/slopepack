// M8-02: the reality view. A separate page with its own plain WebGL renderer (`three`, never `three/webgpu`:
// Spark 2 needs WebGL 2). The splat is a backdrop behind the parcel outline. This page imports no design
// ops, no engine and no kernel; the session it uses can read, never write (session.ts).
import * as THREE from "three";
import type { Pack } from "../../pack";
import { emptyDoc } from "../doc/document.ts";
import { resolveBackend, type BackendModule } from "./loader.ts";
import { openRealitySession, type RealitySession } from "./session.ts";
import type { ControlPair } from "./align.ts";

const byId = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const status = byId<HTMLElement>("status");
const say = (text: string) => { status.textContent = text; };
const canvas = byId<HTMLCanvasElement>("c");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: false });
renderer.setClearColor(0xe9eef0);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 2000);
camera.position.set(0, 40, 60);
camera.lookAt(0, 0, 0);
let frame = 0;
/** Spark sorts and redraws every frame, so the page runs a loop once a splat is shown. */
const loop = () => { draw(); frame = requestAnimationFrame(loop); };
const draw = () => { renderer.setSize(innerWidth, innerHeight, false); camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.render(scene, camera); };
addEventListener("resize", draw);
draw();

/** The parcel outline in three.js coordinates ([x, z, -y]), pack-local metres. */
let parcelDrawn = false;
function drawParcel(pack: Pack): void {
  if (parcelDrawn) return;
  parcelDrawn = true;
  for (const polygon of pack.layers.parcel.polygons) {
    for (const ring of polygon) {
      const points = ring.map(([x, y]) => new THREE.Vector3(x, 0, -y));
      scene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color: 0x222222 })));
    }
  }
}

let session: RealitySession | null = null;
byId<HTMLButtonElement>("go").addEventListener("click", async () => {
  try {
    const splat = byId<HTMLInputElement>("splat").files?.[0], pairsFile = byId<HTMLInputElement>("pairs").files?.[0];
    const packFile = byId<HTMLInputElement>("pack").files?.[0];
    if (!splat || !pairsFile) return say("Choose a splat file and a control-points file.");
    const pack = packFile ? (JSON.parse(await packFile.text()) as Pack) : null;
    if (pack) drawParcel(pack);
    const { pairs, survey_sigma_m } = JSON.parse(await pairsFile.text()) as { pairs: ControlPair[]; survey_sigma_m: number };
    const result = await resolveBackend(import.meta.glob<BackendModule>("./spark-backend.ts"), { renderer, scene, camera });
    if (result.status === "unknown") return say(`Unknown: ${result.reason}`);
    session?.close();
    // The page passes an empty document on purpose: it draws no design, only the parcel outline, and writes nothing.
    session = openRealitySession({ doc: emptyDoc(), terrain: { heights: new Float32Array(0) }, backend: result.backend });
    const fit = await session.align({ file: new Uint8Array(await splat.arrayBuffer()), pairs, survey_sigma_m });
    if (fit.status !== "pass") return say(`Unknown: ${fit.reason}`);
    await session.show();
    cancelAnimationFrame(frame);
    loop();
    say(`Aligned (inferred, illustrative). RMS ${fit.rms_m.toFixed(3)} m, sigma ${fit.sigma0_m.toFixed(3)} m, ${fit.dof} degrees of freedom. Backdrop only.`);
    draw();
  } catch (error) {
    console.error(error);
    say(`Unknown: ${error instanceof Error ? error.message : String(error)}`);
  }
});
