// Test-only page for tests/viewer/test_hatch_pixels.py. Renders a hatched box, a hatched
// InstancedMesh (two instances) and a solid box through the real adapter (forced WebGL 2 with
// ?renderer=webgl) and `upgradeLegacy`, seen from straight above, and counts the pixels that show
// the clear colour in each box's top face. Reports window.__hatch; decides nothing itself.
import * as THREE from "three";
import { createRenderer, rendererChoice } from "../render/adapter";
import { upgradeLegacy } from "../render/legacy";
import { inferredMaterial } from "../../studio/massing";

const WIDTH = 720, HEIGHT = 240, PX_PER_M = 60, HEIGHT_M = 1.25, SIZE_M = 2, INSET_PX = 6;
const CLEAR = 0xff00ff; // pure magenta, never a lit colour of the boxes

interface Region { pixels: number; background: number; left: number; top: number; rows: string[] }
const out = ((window as unknown as { __hatch: Record<string, unknown> }).__hatch = { ready: false });

function region(data: ImageData, centerX: number): Region {
  const half = (SIZE_M * PX_PER_M) / 2 - INSET_PX;
  const cy = HEIGHT / 2;
  const left = Math.round(centerX - half), top = Math.round(cy - half);
  const rows: string[] = [];
  let pixels = 0, background = 0;
  for (let y = top; y < cy + half; y++) {
    let row = "";
    for (let x = left; x < centerX + half; x++) {
      const i = (y * WIDTH + x) * 4;
      pixels++;
      const isBackground = data.data[i] === 255 && data.data[i + 1] === 0 && data.data[i + 2] === 255;
      if (isBackground) background++;
      row += isBackground ? "1" : "0";
    }
    rows.push(row);
  }
  return { pixels, background, left, top, rows };
}

async function main(): Promise<void> {
  const canvas = document.getElementById("c") as HTMLCanvasElement;
  const adapter = await createRenderer(canvas, { choice: rendererChoice(location.search), antialias: false, clearColor: CLEAR, maxPixelRatio: 1 });
  adapter.setPixelRatio(1);
  adapter.setSize(WIDTH, HEIGHT);

  const scene = new THREE.Scene();
  scene.add(new THREE.AmbientLight(0xffffff, 3));
  const box = new THREE.BoxGeometry(SIZE_M, HEIGHT_M, SIZE_M);
  const xs = { hatchedBox: -4.5, hatchedInstanceA: -1.5, hatchedInstanceB: 1.5, solidBox: 4.5 };

  const hatchedBox = new THREE.Mesh(box, inferredMaterial(0x00aa00, 0.6));
  hatchedBox.position.x = xs.hatchedBox;
  const instanced = new THREE.InstancedMesh(box, inferredMaterial(0x00aa00, 0.6), 2);
  instanced.setMatrixAt(0, new THREE.Matrix4().makeTranslation(xs.hatchedInstanceA, 0, 0));
  instanced.setMatrixAt(1, new THREE.Matrix4().makeTranslation(xs.hatchedInstanceB, 0, 0));
  const solid = new THREE.Mesh(box, new THREE.MeshLambertMaterial({ color: 0x00aa00 }));
  solid.position.x = xs.solidBox;
  scene.add(hatchedBox, instanced, solid);
  upgradeLegacy(scene);

  // Straight down the -y axis, 60 px per metre, x to the right and z down the screen.
  const camera = new THREE.OrthographicCamera(-WIDTH / 2 / PX_PER_M, WIDTH / 2 / PX_PER_M, HEIGHT / 2 / PX_PER_M, -HEIGHT / 2 / PX_PER_M, 0.1, 20);
  camera.up.set(0, 0, -1);
  camera.position.set(0, 10, 0);
  camera.lookAt(0, 0, 0);

  adapter.render(scene, camera);
  // Read in the same task as the draw, so the drawing buffer is still valid without preserveDrawingBuffer.
  const copy = document.createElement("canvas");
  copy.width = WIDTH; copy.height = HEIGHT;
  const context = copy.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(canvas, 0, 0);
  const data = context.getImageData(0, 0, WIDTH, HEIGHT);
  const regions: Record<string, Region> = {};
  for (const [name, x] of Object.entries(xs)) regions[name] = region(data, WIDTH / 2 + x * PX_PER_M);
  Object.assign(out, { ready: true, backend: adapter.backend, regions });
}

main().catch(error => Object.assign(out, { error: String(error) }));
