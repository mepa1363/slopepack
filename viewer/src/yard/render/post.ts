// Post (spec §8.2, M2-06): GTAO at half resolution, a selection outline, and SMAA. The `low` tier
// keeps only the outline. SMAA is imported lazily so it stays out of the first-frame chunk.
//
// The outline is a mask pass (selected objects only, on SELECTION_LAYER, drawn flat white) dilated
// by exactly OUTLINE_PX with a disc kernel, minus the object itself. dilate.ts is its CPU reference.
import * as THREE from "three";
import { MeshBasicNodeMaterial, RenderPipeline } from "three/webgpu";
import { builtinAOContext, float, mrt, normalView, pass, screenSize, screenUV, vec2, vec3, vec4 } from "three/tsl";
import { ao } from "three/examples/jsm/tsl/display/GTAONode.js";
import { TIERS, type Tier } from "./tiers";

export const SELECTION_LAYER = 1;
export const OUTLINE_PX = 2;
export const OUTLINE_COLOUR = 0x23352b; // --ink

export type PostView = "final" | "mask" | "outline";

export interface Post {
  render(): void;
  /** Debug and test views of the intermediate passes. */
  setView(view: PostView): void;
  setSize(width: number, height: number): void;
  enableSmaa(): Promise<void>;
  dispose(): void;
}

export function createPost(renderer: THREE.WebGLRenderer | unknown, scene: THREE.Scene, camera: THREE.Camera, tier: Tier): Post {
  const settings = TIERS[tier];
  const pipeline = new RenderPipeline(renderer as never);

  // Colour, with ambient occlusion on tiers that have it.
  const scenePass = pass(scene, camera);
  let colour: ReturnType<typeof pass> | unknown = scenePass;
  if (settings.gtao) {
    const prePass = pass(scene, camera);
    prePass.setMRT(mrt({ output: normalView }));
    const occlusion = ao(prePass.getTextureNode("depth"), prePass.getTextureNode(), camera as THREE.PerspectiveCamera);
    occlusion.resolutionScale = 0.5; // half resolution
    scenePass.contextNode = builtinAOContext(occlusion.getTextureNode().sample(screenUV).r);
  }

  // Selection mask: only objects on SELECTION_LAYER, flat white on black.
  const maskCamera = camera.clone() as THREE.PerspectiveCamera;
  maskCamera.layers.set(SELECTION_LAYER);
  const maskPass = pass(scene, maskCamera);
  maskPass.overrideMaterial = new MeshBasicNodeMaterial({ color: 0xffffff });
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
  pipeline.outputNode = views.final as never;

  return {
    render() {
      maskCamera.position.copy(camera.position);
      maskCamera.quaternion.copy(camera.quaternion);
      maskCamera.projectionMatrix.copy((camera as THREE.PerspectiveCamera).projectionMatrix);
      maskCamera.projectionMatrixInverse.copy((camera as THREE.PerspectiveCamera).projectionMatrixInverse);
      maskCamera.updateMatrixWorld(true);
      pipeline.render();
    },
    setView(view) { pipeline.outputNode = views[view] as never; pipeline.needsUpdate = true; },
    setSize() { /* the pipeline follows the renderer size */ },
    async enableSmaa() {
      if (tier === "low") return; // low tier: no SMAA
      const { smaa } = await import("three/examples/jsm/tsl/display/SMAANode.js");
      pipeline.outputNode = smaa(views.final as never) as never;
      pipeline.needsUpdate = true;
    },
    dispose() { pipeline.dispose(); },
  };
}
