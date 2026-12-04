// Make it real pass capture on a fixture with exact answers: a deck plane 10 m in front of the camera over the
// centre and a fence plane 13 m away over the top of the view. Reports samples of the depth and id passes and the
// size and a centre pixel of the two PNGs.
import * as THREE from "three";
import type { CaseContext, CaseResult } from "../main";
import { MeshBasicNodeMaterial } from "three/webgpu";
import { positionLocal, vec3 } from "three/tsl";
import { capturePasses } from "../../render/passes";

const b64 = (text: string): Uint8Array => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));

async function decode(png: string): Promise<{ w: number; h: number; centre: number[] }> {
  const image = new Image();
  image.src = `data:image/png;base64,${png}`;
  await image.decode();
  const canvas = document.createElement("canvas");
  canvas.width = image.width; canvas.height = image.height;
  const context = canvas.getContext("2d")!;
  context.drawImage(image, 0, 0);
  return { w: image.width, h: image.height, centre: [...context.getImageData(image.width / 2, image.height / 2, 1, 1).data] };
}

export async function run({ adapter }: CaseContext): Promise<CaseResult> {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x336699);
  const root = new THREE.Group();
  const tagged = (id: string, kind: string, mesh: THREE.Mesh): THREE.Group => {
    const g = new THREE.Group();
    g.userData.objectId = id;
    g.userData.objectKind = kind;
    g.add(mesh);
    return g;
  };
  const deck = new THREE.Mesh(new THREE.PlaneGeometry(4, 4), new THREE.MeshBasicMaterial({ color: 0x808080 }));
  const fence = new THREE.Mesh(new THREE.PlaneGeometry(20, 3.5).translate(0, 4.25, -3), new THREE.MeshBasicMaterial({ color: 0xaa5522 }));
  // A ground plane whose heights exist only in `positionNode` (like the terrain): flat geometry at y = -3, lifted 1 m.
  const lifted = new MeshBasicNodeMaterial({ color: 0x66aa66 });
  lifted.positionNode = positionLocal.add(vec3(0, 1, 0));
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(40, 40, 1, 1).rotateX(-Math.PI / 2).translate(0, -3, 0), lifted);
  scene.add(ground);
  root.add(tagged("deck:1", "deck", deck), tagged("fence:2", "fence", fence));
  scene.add(root);
  const camera = new THREE.PerspectiveCamera(50, 4 / 3, 0.1, 100);
  camera.position.set(0, 0, 10);
  camera.updateMatrixWorld(true);
  const passes = await capturePasses({ renderer: adapter.renderer, root, camera });
  const depth = new Float32Array(b64(passes.depth_f32).buffer.slice(0));
  const ids = new Uint32Array(b64(passes.ids_u32).buffer.slice(0));
  const at = (x: number, y: number): { id: number; depth: number } => ({ id: ids[y * 1024 + x]!, depth: depth[y * 1024 + x]! });
  return {
    centre: at(512, 384), top: at(512, 10), corner: at(2, 765), length: [depth.length, ids.length],
    rgb: await decode(passes.rgb_png), clay: await decode(passes.clay_png), objects: passes.objects, ground: at(512, 700), camera: passes.camera,
  };
}
