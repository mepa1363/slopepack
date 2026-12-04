// Make it real pass capture (M7 D17): draws the current view four ways at the engine's size (1024 x 768):
// the picture, a clay version, and one data pass whose R is axial depth in metres and G is the object code.
// Lazy: nothing imports this statically (the Light panel does `import()` on the first ask).
// The pure half (camera model, codes, readback split) is `passes-pure.ts`.
import {
  Color, Mesh, MeshBasicNodeMaterial, MeshStandardNodeMaterial, PerspectiveCamera, RenderTarget, FloatType, RGBAFormat,
  SRGBColorSpace, UnsignedByteType, type Material, type Object3D, type Scene, type WebGPURenderer,
} from "three/webgpu";
import { float, positionView, vec4 } from "three/tsl";
import * as copy from "../hud/copy.ts";
import { PassRefusal } from "../hud/make-it-real.ts";
import { backendOf } from "./adapter.ts";
import { codesFor, engineCamera, PASS_SIZE, splitData, toBase64, type ObjectGroup } from "./passes-pure.ts";

export interface CapturedPasses {
  camera: unknown;
  rgb_png: string;
  clay_png: string;
  depth_f32: string;
  ids_u32: string;
  objects: { id: string; kind: string; code: number }[];
}

function sceneAbove(object: Object3D): Scene | null {
  for (let o: Object3D | null = object; o; o = o.parent) if ((o as Scene).isScene) return o as Scene;
  return null;
}

function worldAbove(object: Object3D): Object3D | null {
  for (let o: Object3D | null = object; o; o = o.parent) if (o.name === "yard-world") return o;
  return null;
}

function objectIdOf(mesh: Object3D): string | null {
  for (let o: Object3D | null = mesh; o; o = o.parent) if (typeof o.userData.objectId === "string") return o.userData.objectId;
  return null;
}

async function toPng(rgba: Uint8Array, flipY: boolean): Promise<string> {
  const { w, h } = PASS_SIZE;
  const canvas = document.createElement("canvas");
  canvas.width = w; canvas.height = h;
  const context = canvas.getContext("2d")!;
  const image = context.createImageData(w, h);
  for (let row = 0; row < h; row++) {
    const from = flipY ? h - 1 - row : row;
    image.data.set(rgba.subarray(from * w * 4, (from + 1) * w * 4), row * w * 4);
  }
  context.putImageData(image, 0, 0);
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new PassRefusal(copy.makeRealNoPasses);
  return toBase64(new Uint8Array(await blob.arrayBuffer()));
}

export async function capturePasses(opts: { renderer: WebGPURenderer; root: Object3D; camera: { isCamera?: boolean } }): Promise<CapturedPasses> {
  const { renderer, root } = opts;
  const scene = sceneAbove(root);
  if (!scene) throw new PassRefusal(copy.makeRealNoPasses);
  if ((worldAbove(root)?.scale.y ?? 1) !== 1) throw new PassRefusal(copy.makeRealFlatOnly);
  const source = opts.camera as PerspectiveCamera;
  const model = engineCamera(source); // refuses Plan
  const view = new PerspectiveCamera(source.fov, PASS_SIZE.w / PASS_SIZE.h, source.near, source.far);
  source.matrixWorld.decompose(view.position, view.quaternion, view.scale);
  view.updateMatrixWorld(true);

  const groups: ObjectGroup[] = [];
  scene.traverse((o) => { if (typeof o.userData.objectId === "string" && typeof o.userData.objectKind === "string") groups.push({ id: o.userData.objectId, kind: o.userData.objectKind }); });
  const objects = codesFor(groups);
  const codeOf = new Map(objects.map((o) => [o.id, o.code]));

  const { w, h } = PASS_SIZE;
  const flipY = backendOf(renderer as never) === "webgl2";
  const picture = new RenderTarget(w, h, { type: UnsignedByteType, format: RGBAFormat, samples: 0 });
  picture.texture.colorSpace = SRGBColorSpace;
  const clay = new RenderTarget(w, h, { type: UnsignedByteType, format: RGBAFormat, samples: 0 });
  clay.texture.colorSpace = SRGBColorSpace;
  const data = new RenderTarget(w, h, { type: FloatType, format: RGBAFormat, samples: 0 });

  const meshes: Mesh[] = [];
  const hidden: Object3D[] = [];
  scene.traverse((o) => {
    if ((o as Mesh).isMesh && !o.userData.handleFor) meshes.push(o as Mesh);
    else if (o.visible && o !== scene && !(o as { isGroup?: boolean }).isGroup && !(o as { isLight?: boolean }).isLight && !o.children.length) hidden.push(o);
  });
  // One data material per (code, source material): it keeps the source's vertex placement (`positionNode`,
  // which is where the terrain's heights live), side and alpha test, so depth is of the drawn surface.
  const dataMaterials = new Map<Material, Map<number, Material>>();
  const dataMaterial = (code: number, source: Material): Material => {
    const byCode = dataMaterials.get(source) ?? new Map<number, Material>();
    dataMaterials.set(source, byCode);
    let m = byCode.get(code);
    if (!m) {
      const node = new MeshBasicNodeMaterial();
      node.colorNode = vec4(positionView.z.negate(), float(code), 0, 1);
      node.toneMapped = false;
      node.side = source.side;
      node.alphaTest = source.alphaTest;
      node.positionNode = (source as MeshBasicNodeMaterial).positionNode ?? null;
      m = node;
      byCode.set(code, m);
    }
    return m;
  };
  const clayMaterial = new MeshStandardNodeMaterial({ color: new Color(0xd9d4ca), roughness: 1, metalness: 0 });

  const before = { target: renderer.getRenderTarget(), background: scene.background, override: scene.overrideMaterial, alpha: renderer.getClearAlpha(), color: renderer.getClearColor(new Color()).clone() };
  const swapped = meshes.map((m) => ({ mesh: m, material: m.material, visible: m.visible }));
  try {
    renderer.setRenderTarget(picture);
    renderer.render(scene, view);

    for (const o of hidden) o.visible = false;
    scene.overrideMaterial = clayMaterial;
    renderer.setRenderTarget(clay);
    renderer.render(scene, view);

    scene.overrideMaterial = null;
    scene.background = null;
    renderer.setClearColor(0x000000, 0);
    for (const s of swapped) { const id = objectIdOf(s.mesh); s.mesh.material = dataMaterial(id === null ? 0 : (codeOf.get(id) ?? 0), s.material as Material); }
    renderer.setRenderTarget(data);
    renderer.render(scene, view);
  } catch (error) {
    console.warn("pass capture: drawing failed", error);
    picture.dispose(); clay.dispose(); data.dispose(); clayMaterial.dispose();
    for (const byCode of dataMaterials.values()) for (const m of byCode.values()) m.dispose();
    throw new PassRefusal(copy.makeRealNoPasses); // a device without float targets or the node materials
  } finally {
    for (const s of swapped) { s.mesh.material = s.material; s.mesh.visible = s.visible; }
    for (const o of hidden) o.visible = true;
    scene.background = before.background;
    scene.overrideMaterial = before.override;
    renderer.setClearColor(before.color, before.alpha);
    renderer.setRenderTarget(before.target);
  }
  try {
    const [rgb, clayPixels, floats] = await Promise.all([
      renderer.readRenderTargetPixelsAsync(picture, 0, 0, w, h),
      renderer.readRenderTargetPixelsAsync(clay, 0, 0, w, h),
      renderer.readRenderTargetPixelsAsync(data, 0, 0, w, h),
    ]);
    const split = splitData(floats as Float32Array, w, h, flipY);
    return {
      camera: model,
      rgb_png: await toPng(rgb as Uint8Array, flipY),
      clay_png: await toPng(clayPixels as Uint8Array, flipY),
      depth_f32: toBase64(new Uint8Array(split.depth.buffer)),
      ids_u32: toBase64(new Uint8Array(split.ids.buffer)),
      objects,
    };
  } catch (error) {
    if (error instanceof PassRefusal) throw error;
    console.warn("pass capture: readback failed", error);
    throw new PassRefusal(copy.makeRealNoPasses);
  } finally {
    picture.dispose(); clay.dispose(); data.dispose(); clayMaterial.dispose();
    for (const byCode of dataMaterials.values()) for (const m of byCode.values()) m.dispose();
  }
}
