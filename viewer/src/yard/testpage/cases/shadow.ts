// M2-05: the parcel-fitted shadow. A 2 m box on a flat GPU terrain, sun due south at 45 degrees: the shadow
// of the box's top edge lands 2 m north of its north face (three z = -3). Reports the red channel at
// points in the predicted shadow, beyond it, and on the sunny side, seen from straight above.
import * as THREE from "three";
import type { Terrain } from "../../../pack";
import { buildGpuTerrain } from "../../render/terrain";
import { aimLight } from "../../render/sun";
import type { CaseContext, CaseResult } from "../main";

const PPM = 30;

// Raised 5 m so a shadow receiver drawn at the undisplaced position (height 0) would be in the wrong place.
const GROUND = 5;

function flat(n: number): Terrain {
  const z = new Float32Array(n * n).fill(GROUND), status = new Uint8Array(n * n).fill(1), zeros = new Float32Array(n * n);
  return { width: n, height: n, cell: 1, x0: -10, y0: 10, z, status, deriveStatus: status.slice(), flowStatus: status.slice(),
    slope: zeros.slice(), aspect: zeros, flowDir: zeros, flowAcc: zeros };
}

export async function run({ canvas, adapter, search }: CaseContext): Promise<CaseResult> {
  const look = search.get("look"); // M9-02: "stylized" | "realistic" draws a flat registry-material ground; absent keeps the M2-05 terrain
  const renderer = adapter.renderer;
  renderer.shadowMap.enabled = true;
  const terrain = buildGpuTerrain(flat(21), 256);
  terrain.mesh.receiveShadow = true;
  let ground: THREE.Mesh = terrain.mesh;
  let dispose = () => {};
  if (look === "stylized" || look === "realistic") {
    const geometry = new THREE.PlaneGeometry(20, 20).rotateX(-Math.PI / 2);
    let material: THREE.Material;
    if (look === "stylized") material = (await import("../../render/materials/stylized")).getMaterial("pavers", "stylized");
    else {
      const materials = (await import("../../render/materials/realistic")).createRealisticMaterials(renderer, "1k");
      await materials.load(["pavers"]);
      material = materials.get("pavers");
      dispose = () => materials.dispose();
    }
    ground = new THREE.Mesh(geometry, material);
    ground.position.y = GROUND;
    ground.receiveShadow = true;
  }
  const box = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), new THREE.MeshLambertMaterial({ color: 0xcccccc }));
  box.position.set(0, GROUND + 1, 0);
  box.castShadow = true;
  const sun = new THREE.DirectionalLight(0xffffff, 3);
  const scene = new THREE.Scene();
  scene.add(ground, box, sun, sun.target, new THREE.AmbientLight(0xffffff, 0.4));
  const parcel = new THREE.Box3(new THREE.Vector3(-10, GROUND, -10), new THREE.Vector3(10, GROUND + 2, 10));
  const alt = Math.PI / 4;
  aimLight(sun, parcel, new THREE.Vector3(0, Math.sin(alt), Math.cos(alt)), 2048); // sun in the south: +z
  const W = canvas.width, H = canvas.height;
  const camera = new THREE.OrthographicCamera(-W / 2 / PPM, W / 2 / PPM, H / 2 / PPM, -H / 2 / PPM, 0.1, 100);
  camera.up.set(0, 0, -1); // north up the screen
  camera.position.set(0, GROUND + 40, 0);
  camera.lookAt(0, GROUND, 0);
  adapter.renderer.setClearColor(0xff00ff);
  adapter.render(scene, camera);
  const copy = document.createElement("canvas");
  copy.width = W; copy.height = H;
  const context = copy.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(canvas, 0, 0);
  const red = (east: number, z: number): number => {
    const px = Math.round(W / 2 + east * PPM), py = Math.round(H / 2 + z * PPM);
    return context.getImageData(px, py, 1, 1).data[0]!;
  };
  // A north-south scan at east = 0 over the shadow (z from -6 to -1.2, clear of the box): the pixel rows where
  // the ground crosses the midpoint of its own range, so the edges do not depend on the material's brightness.
  const scan: number[] = [];
  for (let py = Math.round(H / 2 - 6 * PPM); py <= Math.round(H / 2 - 1.2 * PPM); py++) scan.push(context.getImageData(Math.round(W / 2), py, 1, 1).data[0]!);
  const mid = (Math.min(...scan) + Math.max(...scan)) / 2;
  const edges: number[] = [];
  for (let i = 1; i < scan.length; i++) if ((scan[i - 1]! < mid) !== (scan[i]! < mid)) edges.push(i);
  dispose();
  return {
    edges, look,
    inShadow: red(0, -2), beyondShadow: red(0, -4.5), sunnySide: red(0, 3), sideOfShadow: red(4, -2),
  };
}
