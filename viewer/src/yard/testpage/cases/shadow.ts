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

export function run({ canvas, adapter }: CaseContext): CaseResult {
  const renderer = adapter.renderer;
  renderer.shadowMap.enabled = true;
  const terrain = buildGpuTerrain(flat(21), 256);
  terrain.mesh.receiveShadow = true;
  const box = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), new THREE.MeshLambertMaterial({ color: 0xcccccc }));
  box.position.set(0, GROUND + 1, 0);
  box.castShadow = true;
  const sun = new THREE.DirectionalLight(0xffffff, 3);
  const scene = new THREE.Scene();
  scene.add(terrain.mesh, box, sun, sun.target, new THREE.AmbientLight(0xffffff, 0.4));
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
  return {
    inShadow: red(0, -2), beyondShadow: red(0, -4.5), sunnySide: red(0, 3), sideOfShadow: red(4, -2),
  };
}
