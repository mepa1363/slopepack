// Post (spec §8.2, M2-06, M9-02): GTAO at half resolution, a selection outline, and SMAA. The `low` tier
// keeps only the outline. SMAA, and in the realistic look TRAA and SSR, are imported lazily so they stay
// out of the first-frame chunk. `nodes` is post-plan.ts's list for the look and tier.
//
// The outline is a mask pass (selected objects only, on SELECTION_LAYER, drawn flat white) dilated
// by exactly OUTLINE_PX with a disc kernel, minus the object itself. dilate.ts is its CPU reference.
import * as THREE from "three";
import { MeshBasicNodeMaterial, RenderPipeline, type WebGPURenderer } from "three/webgpu";
import { builtinAOContext, colorToDirection, directionToColor, float, metalness, mrt, normalView, output, pass, roughness, screenSize, screenUV, vec2, vec3, vec4, velocity } from "three/tsl";
import { ao } from "three/examples/jsm/tsl/display/GTAONode.js";
import { TIERS, type Tier } from "./tiers";
import { DEFAULT_LOOK, TRAA_SETTLE_FRAMES, postNodes, type Look, type PostNode } from "./post-plan";

export const SELECTION_LAYER = 1;
export const OUTLINE_PX = 2;
export const OUTLINE_COLOUR = 0x23352b; // --ink

export type PostView = "final" | "mask" | "outline";

export interface Post {
  render(): void;
  /** Debug and test views of the intermediate passes. */
  setView(view: PostView): void;
  enableSmaa(): Promise<void>;
  /** The realistic look's TRAA (and SSR on the high tier), imported lazily. A no-op in the stylized look and on the low tier. Call before the first render. */
  enableRealistic(): Promise<void>;
  /** The node list this pipeline is built from (post-plan.ts). */
  readonly nodes: PostNode[];
  /** Frames to draw after the last change so TRAA converges; 0 without TRAA. */
  settleFrames(): number;
  dispose(): void;
}

export function createPost(renderer: WebGPURenderer, scene: THREE.Scene, camera: THREE.Camera, tier: Tier, look: Look = DEFAULT_LOOK): Post {
  const nodes = postNodes(look, tier);
  const settings = TIERS[tier];
  const pipeline = new RenderPipeline(renderer);

  // Colour, with ambient occlusion on tiers that have it.
  const scenePass = pass(scene, camera);
  const preDisposables: { dispose?: () => void }[] = [];
  let colour: ReturnType<typeof pass> | unknown = scenePass;
  if (settings.gtao) {
    const prePass = pass(scene, camera);
    prePass.setMRT(mrt({ output: normalView }));
    preDisposables.push(prePass);
    const occlusion = ao(prePass.getTextureNode("depth"), prePass.getTextureNode(), camera as THREE.PerspectiveCamera);
    occlusion.resolutionScale = 0.5; // half resolution
    scenePass.contextNode = builtinAOContext(occlusion.getTextureNode().sample(screenUV).r);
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
    return vec4(b.rgb.mul(float(1).sub(ring)).add(ink.mul(ring)), 1);
  };

  const views: Record<PostView, unknown> = {
    final: composite(colour),
    mask: vec4(self, self, self, 1),
    outline: vec4(ring, ring, ring, 1),
  };
  let finalOutput: unknown = views.final;
  let realistic = false;
  const reflective: (THREE.Material & { mrtNode: unknown })[] = []; // materials given an SSR metalness output; undone on dispose
  pipeline.outputNode = finalOutput as never;
  const disposables: { dispose?: () => void }[] = [scenePass, maskPass, maskMaterial, ...preDisposables];

  let enabling: Promise<void> | null = null;
  async function buildRealistic(): Promise<void> {
    const withSsr = nodes.includes("ssr");
    const [{ traa }, ssrModule] = await Promise.all([
      import("three/examples/jsm/tsl/display/TRAANode.js"),
      withSsr ? import("three/examples/jsm/tsl/display/SSRNode.js") : null,
    ]);
    // One scene pass writes colour and velocity (TRAA), plus normal, metalness and roughness for SSR.
    // Only materials that set `mrtNode` metalness (pavers) reflect; the rest write their own metalness, 0.
    if (withSsr) scene.traverse(o => {
      const m = o instanceof THREE.Mesh && !Array.isArray(o.material) ? (o.material as THREE.Material & { mrtNode: unknown }) : null;
      if (m?.userData.ssr && !reflective.includes(m)) { m.mrtNode = mrt({ metalness: float(1) }); m.needsUpdate = true; reflective.push(m); }
    });
    scenePass.setMRT(mrt(withSsr
      ? { output, velocity, normal: directionToColor(normalView), metalness, roughness }
      : { output, velocity }));
    let beauty: unknown = scenePass.getTextureNode();
    if (ssrModule) {
      const reflections = ssrModule.ssr(
        scenePass.getTextureNode(), scenePass.getTextureNode("depth"), colorToDirection(scenePass.getTextureNode("normal")),
        { metalnessNode: scenePass.getTextureNode("metalness").r, roughnessNode: scenePass.getTextureNode("roughness").r, camera: camera as never },
      );
      disposables.push(reflections as never);
      // rgb only: the hit distance in SSR's alpha must not enter the colour alpha TRAA keeps in its history
      beauty = (beauty as { add(n: unknown): unknown }).add(vec4((reflections as unknown as { rgb: never }).rgb, 0));
    }
    const resolved = traa(beauty as never, scenePass.getTextureNode("depth"), scenePass.getTextureNode("velocity"), camera as never);
    disposables.push(resolved as never);
    views.final = composite(resolved);
    finalOutput = views.final;
    pipeline.outputNode = finalOutput as never;
    pipeline.needsUpdate = true;
    realistic = true;
  
  }

  return {
    render() { pipeline.render(); },
    setView(view) { pipeline.outputNode = (view === "final" ? finalOutput : views[view]) as never; pipeline.needsUpdate = true; },
    nodes,
    settleFrames: () => (realistic ? TRAA_SETTLE_FRAMES : 0),
    enableRealistic() {
      if (look !== "realistic" || tier === "low") return Promise.resolve();
      return (enabling ??= buildRealistic()); // one build, however many callers
    },
    async enableSmaa() {
      if (tier === "low" || look === "realistic") return; // low tier: no SMAA; TRAA replaces it in the realistic look
      const { smaa } = await import("three/examples/jsm/tsl/display/SMAANode.js");
      const node = smaa(views.final as never);
      disposables.push(node as never);
      finalOutput = node;
      pipeline.outputNode = node as never;
      pipeline.needsUpdate = true;
    },
    dispose() {
      for (const m of reflective) { m.mrtNode = null; m.needsUpdate = true; } // r187 tests `!== null`: undefined would break the next build of this shared material
      for (const d of disposables) d.dispose?.();
      pipeline.dispose();
    },
  };
}
