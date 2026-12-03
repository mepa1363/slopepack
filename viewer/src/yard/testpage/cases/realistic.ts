// M9-01: the realistic pavers material loads its KTX2 set at 1k, compiles, and draws a lit plane.
import * as THREE from "three";
import type { CaseContext, CaseResult } from "../main";

export async function run({ canvas, adapter, search }: CaseContext): Promise<CaseResult> {
  const res = search.get("res") === "2k" ? "2k" : "1k";
  const { createRealisticMaterials } = await import("../../render/materials/realistic");
  const materials = createRealisticMaterials(adapter.renderer, res);
  await materials.load(["pavers"]);
  const pavers = materials.get("pavers");
  const color = materials.texture("pavers", "color"), orm = materials.texture("pavers", "orm");

  const scene = new THREE.Scene();
  const sun = new THREE.DirectionalLight(0xffffff, 3);
  sun.position.set(0, 5, 5);
  scene.add(sun, new THREE.AmbientLight(0xffffff, 0.5));
  scene.add(new THREE.Mesh(new THREE.PlaneGeometry(4, 4), pavers));
  const camera = new THREE.PerspectiveCamera(40, canvas.width / canvas.height, 0.1, 50);
  camera.position.set(0, 0, 6);
  adapter.renderer.setClearColor(0xff00ff);
  adapter.render(scene, camera);
  const copy = document.createElement("canvas");
  copy.width = canvas.width; copy.height = canvas.height;
  const context = copy.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(canvas, 0, 0);
  const data = context.getImageData(0, 0, canvas.width, canvas.height).data;
  let drawn = 0;
  for (let i = 0; i < data.length; i += 4) if (!(data[i] === 255 && data[i + 1] === 0 && data[i + 2] === 255)) drawn++;

  const out = {
    materialType: pavers.type,
    textureWidth: (color.image as { width: number }).width,
    colorSpace: color.colorSpace, // as parsed by KTX2Loader from the file, not set by our code
    ormColorSpace: orm.colorSpace,
    kind: pavers.userData.kind,
    drawnPixels: drawn,
    totalPixels: canvas.width * canvas.height,
  };
  materials.dispose();
  return out;
}
