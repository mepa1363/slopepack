// M9-02: the HDRI sky loads from its KTX2 file, samples linearly, becomes background and environment, and
// clear() puts the scene's own background and environment back.
import * as THREE from "three";
import type { CaseContext, CaseResult } from "../main";

export async function run({ adapter, search }: CaseContext): Promise<CaseResult> {
  const res = search.get("res") === "2k" ? "2k" : "1k";
  const { loadSky } = await import("../../render/sky");
  const sky = await loadSky(adapter.renderer, res);
  const scene = new THREE.Scene();
  const background = new THREE.Color(0xe7ebe3);
  scene.background = background;
  sky.apply(scene);
  const texture = scene.background as unknown as THREE.Texture;
  const out: Record<string, unknown> = {
    isTexture: texture.isTexture === true,
    environmentIsBackground: scene.environment === texture,
    mapping: texture.mapping === THREE.EquirectangularReflectionMapping,
    colorSpace: texture.colorSpace,
    linear: texture.minFilter === THREE.LinearFilter && texture.magFilter === THREE.LinearFilter,
    halfFloat: texture.type === THREE.HalfFloatType,
    width: (texture.image as { width: number }).width,
  };
  sky.clear(scene);
  out.restoredBackground = scene.background === background;
  out.restoredEnvironment = scene.environment === null;
  sky.dispose();
  return out;
}
