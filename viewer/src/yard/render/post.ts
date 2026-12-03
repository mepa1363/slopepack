// Post (spec §8.2, M2-06): GTAO at half resolution, a selection outline, and SMAA. The `low` tier
// keeps only the outline. SMAA is imported lazily so it stays out of the first-frame chunk.
//
// The outline is a mask pass (selected objects only, on SELECTION_LAYER, drawn flat white) dilated
// by exactly OUTLINE_PX with a disc kernel, minus the object itself. dilate.ts is its CPU reference.
import * as THREE from "three";
import { MeshBasicNodeMaterial, RenderPipeline, type WebGPURenderer } from "three/webgpu";
import {
  builtinAOContext, dot, float, floor, fract, materialColor, mix, modelWorldMatrix, mrt, normalView,
  orthographicDepthToViewZ, pass, perspectiveDepthToViewZ, screenSize, screenUV, select, sin, smoothstep, uniform, vec2, vec3, vec4,
} from "three/tsl";
import { ao } from "three/examples/jsm/tsl/display/GTAONode.js";
import { TIERS, type Tier } from "./tiers";

export const SELECTION_LAYER = 1;
export const OUTLINE_PX = 2;
export const OUTLINE_COLOUR = 0x23352b; // --ink

export type PostView = "final" | "mask" | "outline" | "id" | "ink";

/** The ink outline (UI guide §3.2): 1.5 CSS px in --ink, wobbled by seeded low-frequency noise of 1.25 CSS px. */
export const INK_CSS_PX = 1.5;
export const WOBBLE_CSS_PX = 1.25;
export const WOBBLE_CELL_CSS_PX = 24;
export const WOBBLE_SEED = 0x51de; // fixed: the line may not change between runs or frames
const DEPTH_EDGE = 0.1, NORMAL_EDGE = 0.7, ID_EDGE = 0.002, HALF_COVERAGE = 0.4;

export interface PostOptions {
  /** Draw the ink outline from depth, normal and object-ID edges. Off by default. */
  ink?: boolean;
  /** Device pixels per CSS pixel: scales the line and the wobble. */
  dpr?: number;
  /** Test control: false draws the same line without the wobble. Default true. */
  wobble?: boolean;
}

export interface Post {
  render(): void;
  /** Debug and test views of the intermediate passes. */
  setView(view: PostView): void;
  enableSmaa(): Promise<void>;
  dispose(): void;
}

export function createPost(renderer: WebGPURenderer, scene: THREE.Scene, camera: THREE.Camera, tier: Tier, options: PostOptions = {}): Post {
  const settings = TIERS[tier];
  const pipeline = new RenderPipeline(renderer);

  // Colour, with ambient occlusion on tiers that have it.
  const scenePass = pass(scene, camera);
  const preDisposables: { dispose?: () => void }[] = [];
  let colour: ReturnType<typeof pass> | unknown = scenePass;
  // Depth, normals and an object ID: for GTAO and for the ink edges. With ink, samples 0: an
  // MSAA-resolved ID or normal would be averaged across an edge.
  const wantInk = options.ink === true;
  const prePass = settings.gtao || wantInk ? (wantInk ? pass(scene, camera, { samples: 0 }) : pass(scene, camera)) : null;
  if (prePass) {
    // The ID is a hash of the object's origin and its material colour: two things with the same
    // origin and colour (merged meshes built in world coordinates) share an ID and are told apart by
    // depth and normal alone (ADR 0029, M2-11e notes).
    const idHash = fract(sin(dot(modelWorldMatrix.mul(vec4(0, 0, 0, 1)).xyz.add(materialColor.rgb.mul(7.31)), vec3(12.9898, 78.233, 37.719))).mul(43758.5453));
    prePass.setMRT(wantInk ? mrt({ output: normalView, id: idHash }) : mrt({ output: normalView }));
    preDisposables.push(prePass);
  }
  if (settings.gtao && prePass) {
    const occlusion = ao(prePass.getTextureNode("depth"), prePass.getTextureNode(), camera as THREE.PerspectiveCamera);
    occlusion.resolutionScale = 0.5; // half resolution
    scenePass.contextNode = builtinAOContext(occlusion.getTextureNode().sample(screenUV).r);
  }

  // Ink edges. Each pixel is compared with its neighbours one `step` away (device pixels, rounded
  // from the DPR) in depth, normal and ID; the buffers are read at exact texel centres, never filtered.
  const dpr = options.dpr ?? renderer.getPixelRatio();
  const step = Math.max(1, Math.round(dpr));
  let inkCoverage: unknown = float(0);
  let idView: unknown = vec4(0, 0, 0, 1);
  if (prePass && wantInk) {
    const normalTex = prePass.getTextureNode("output"), idTex = prePass.getTextureNode("id"), depthTex = prePass.getTextureNode("depth");
    const ortho = (camera as THREE.OrthographicCamera).isOrthographicCamera === true;
    const px = screenUV.mul(screenSize);
    // Low-frequency value noise in screen space, seeded: the same on every frame for the same pixel.
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const hash2 = (c: any) => vec2(
      fract(sin(dot(c, vec2(127.1, 311.7)).add(WOBBLE_SEED)).mul(43758.5453)),
      fract(sin(dot(c, vec2(269.5, 183.3)).add(WOBBLE_SEED)).mul(43758.5453)));
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const cellPos: any = px.div(WOBBLE_CELL_CSS_PX * dpr), cell: any = floor(cellPos), f: any = smoothstep(0, 1, fract(cellPos));
    const noise = mix(mix(hash2(cell), hash2(cell.add(vec2(1, 0))), f.x), mix(hash2(cell.add(vec2(0, 1))), hash2(cell.add(vec2(1, 1))), f.x), f.y)
      .mul(2).sub(1); // [-1, 1]
    const home = floor(px.add(noise.mul(options.wobble === false ? 0 : WOBBLE_CSS_PX * dpr))); // wobbled pixel (px is already a texel centre), snapped to its texel
    const uvAt = (dx: number, dy: number) => home.add(vec2(dx, dy)).add(0.5).div(screenSize);
    // The pipeline's own quad is drawn with its own camera, so the built-in cameraNear/cameraFar nodes would
    // read 0 and 1 here: take the scene camera's values.
    const near = uniform(0).onRenderUpdate(() => (camera as THREE.PerspectiveCamera).near);
    const far = uniform(1).onRenderUpdate(() => (camera as THREE.PerspectiveCamera).far);
    const viewZ = (uv: ReturnType<typeof uvAt>) => ortho
      ? orthographicDepthToViewZ(depthTex.sample(uv).r, near, far)
      : perspectiveDepthToViewZ(depthTex.sample(uv).r, near, far);
    const differs = (a: ReturnType<typeof uvAt>, b: ReturnType<typeof uvAt>) => {
      const za = viewZ(a), zb = viewZ(b);
      const depth = za.sub(zb).abs().div(za.abs().max(zb.abs()).max(1e-4)).greaterThan(DEPTH_EDGE);
      const normal = dot(normalTex.sample(a).xyz, normalTex.sample(b).xyz).lessThan(NORMAL_EDGE);
      const id = idTex.sample(a).r.sub(idTex.sample(b).r).abs().greaterThan(ID_EDGE);
      return select(depth.or(normal).or(id), float(1), float(0));
    };
    const here = uvAt(0, 0);
    const full = differs(here, uvAt(step, 0)).max(differs(here, uvAt(0, step)));  // the pixel just before the boundary
    const half = differs(here, uvAt(-step, 0)).max(differs(here, uvAt(0, -step))); // the pixel just after it
    inkCoverage = full.max(half.mul(HALF_COVERAGE));
    const idv = idTex.sample(screenUV).r;
    idView = vec4(idv, idv, idv, 1);
  }

  // Selection mask: only objects on SELECTION_LAYER, flat white on black. Samples 0: a resolved
  // (MSAA) mask would have fractional edges and the ring would overlap the object. The pass
  // ignores the scene's background, fog and the renderer's clear colour. Deviation from "ID
  // pixels": this is the selected object's whole silhouette, not depth-tested against other
  // geometry, so a hidden part of a selected object still gets a ring (ADR 0029, M2-06 notes).
  const maskPass = pass(scene, camera, { samples: 0 });
  const selectionLayers = new THREE.Layers();
  selectionLayers.set(SELECTION_LAYER);
  maskPass.setLayers(selectionLayers);
  const maskMaterial = new MeshBasicNodeMaterial({ color: 0xffffff, fog: false });
  maskPass.overrideMaterial = maskMaterial;
  const updateBefore = maskPass.updateBefore.bind(maskPass);
  maskPass.updateBefore = (frame: unknown) => {
    const { background, fog } = scene;
    const clear = new THREE.Color(), alpha = renderer.getClearAlpha();
    renderer.getClearColor(clear);
    scene.background = null; scene.fog = null;
    renderer.setClearColor(0x000000, 0);
    try { return updateBefore(frame as never); } finally {
      scene.background = background; scene.fog = fog; renderer.setClearColor(clear, alpha);
    }
  };
  const maskTexture = maskPass.getTextureNode();
  const texel = vec2(1, 1).div(screenSize);
  const at = (dx: number, dy: number) => maskTexture.sample(screenUV.add(texel.mul(vec2(dx, dy)))).r;
  let dilated = float(0) as unknown as ReturnType<typeof at>;
  for (let dy = -OUTLINE_PX; dy <= OUTLINE_PX; dy++) {
    for (let dx = -OUTLINE_PX; dx <= OUTLINE_PX; dx++) {
      if (dx * dx + dy * dy <= OUTLINE_PX * OUTLINE_PX) dilated = dilated.max(at(dx, dy));
    }
  }
  const self = maskTexture.sample(screenUV).r;
  const ring = dilated.sub(self).max(0).step(0.5);
  const ink = vec3(new THREE.Color(OUTLINE_COLOUR).r, new THREE.Color(OUTLINE_COLOUR).g, new THREE.Color(OUTLINE_COLOUR).b);
  const composite = (base: unknown) => {
    const b = base as { rgb: typeof ink };
    const inked = b.rgb.mul(float(1).sub(inkCoverage as never)).add(ink.mul(inkCoverage as never)); // ink lines under the selection ring
    return vec4(inked.mul(float(1).sub(ring)).add(ink.mul(ring)), 1);
  };

  const views: Record<PostView, unknown> = {
    final: composite(colour),
    mask: vec4(self, self, self, 1),
    outline: vec4(ring, ring, ring, 1),
    id: idView,
    ink: vec4(inkCoverage as never, inkCoverage as never, inkCoverage as never, 1),
  };
  let finalOutput: unknown = views.final;
  pipeline.outputNode = finalOutput as never;
  const disposables: { dispose?: () => void }[] = [scenePass, maskPass, maskMaterial, ...preDisposables];

  return {
    render() { pipeline.render(); },
    setView(view) { pipeline.outputNode = (view === "final" ? finalOutput : views[view]) as never; pipeline.needsUpdate = true; },
    async enableSmaa() {
      if (tier === "low") return; // low tier: no SMAA
      const { smaa } = await import("three/examples/jsm/tsl/display/SMAANode.js");
      const node = smaa(views.final as never);
      disposables.push(node as never);
      finalOutput = node;
      pipeline.outputNode = node as never;
      pipeline.needsUpdate = true;
    },
    dispose() { for (const d of disposables) d.dispose?.(); pipeline.dispose(); },
  };
}
