// Draws the dig and fill regions of a section as flat ID colours (the ID pass) and reports pixel
// counts, plus a hash of two consecutive still renders to prove they are byte-identical.
import * as THREE from "three";
import type { CaseContext, CaseResult } from "../main";
import { cutSection, type P2 } from "../../scene/section";

const DIG = 0xff0000, FILL = 0x0000ff;

function shape(poly: P2[], colour: number): THREE.Mesh {
  const s = new THREE.Shape(poly.map(([x, y]) => new THREE.Vector2(x, y)));
  return new THREE.Mesh(new THREE.ShapeGeometry(s), new THREE.MeshBasicMaterial({ color: colour, side: THREE.DoubleSide }));
}

export function run({ canvas, adapter }: CaseContext): CaseResult {
  const profile: P2[] = Array.from({ length: 61 }, (_, i) => [2 + i * 0.1, Math.round(0.2 * (2 + i * 0.1) * 1e9) / 1e9]);
  const { dig, fill } = cutSection(profile, 1.0);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xffffff);
  for (const p of dig) scene.add(shape(p, DIG));
  for (const p of fill) scene.add(shape(p, FILL));
  const aspect = canvas.width / canvas.height;
  const camera = new THREE.OrthographicCamera(1.5 * aspect * 2, 8.5 * aspect * 2 - 3.5 * aspect, 2, 0, 0.1, 10);
  camera.left = 1.5; camera.right = 8.5; camera.top = 0.2 + (7 / aspect) / 2 + 0.5; camera.bottom = camera.top - 7 / aspect;
  camera.position.z = 5;
  camera.updateProjectionMatrix();
  const grab = (): Uint8ClampedArray => {
    adapter.render(scene, camera);
    const copy = document.createElement("canvas");
    copy.width = canvas.width; copy.height = canvas.height;
    const context = copy.getContext("2d", { willReadFrequently: true })!;
    context.drawImage(canvas, 0, 0);
    return context.getImageData(0, 0, canvas.width, canvas.height).data;
  };
  const a = grab(), b = grab();
  let digPx = 0, fillPx = 0, identical = true;
  for (let i = 0; i < a.length; i += 4) {
    if (a[i] > 200 && a[i + 1] < 60 && a[i + 2] < 60) digPx++;
    if (a[i + 2] > 200 && a[i] < 60 && a[i + 1] < 60) fillPx++;
    if (a[i] !== b[i] || a[i + 1] !== b[i + 1] || a[i + 2] !== b[i + 2]) identical = false;
  }
  return { digPx, fillPx, identical, regions: [dig.length, fill.length] };
}
