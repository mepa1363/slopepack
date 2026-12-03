// HDRI sky (M9-02): a KTX2 RGBA16F equirectangular map, 1k for phones and the low tier, 2k elsewhere.
// Lazy only (it pulls in KTX2Loader). It lights through `scene.environment` and fills `scene.background`;
// the sun rig still casts the shadows, so the sky never moves them.
import * as THREE from "three";
import { KTX2Loader } from "three/examples/jsm/loaders/KTX2Loader.js";
import type { WebGPURenderer } from "three/webgpu";

const FILES = import.meta.glob("../../../../assets/textures/sky/**/*.ktx2", { eager: true, query: "?url", import: "default" }) as Record<string, string>;

export function skyUrl(res: "1k" | "2k"): string {
  const hit = Object.keys(FILES).find(k => k.endsWith(`/textures/sky/${res}/sky.ktx2`));
  if (!hit) throw new Error(`no sky file at ${res}`);
  return FILES[hit];
}

export interface Sky {
  apply(scene: THREE.Scene): void;
  /** Put back the background and environment `apply` replaced. */
  clear(scene: THREE.Scene): void;
  dispose(): void;
}

export async function loadSky(renderer: WebGPURenderer, res: "1k" | "2k"): Promise<Sky> {
  const loader = new KTX2Loader();
  loader.setTranscoderPath(import.meta.env.DEV ? "/node_modules/three/examples/jsm/libs/basis/" : new URL("./", import.meta.url).href);
  loader.detectSupport(renderer);
  let texture: THREE.Texture;
  try {
    texture = await loader.loadAsync(skyUrl(res));
  } finally {
    loader.dispose();
  }
  // Uncompressed files take the loader's raw path, which samples nearest; a sky wants linear (RGBA16F is filterable).
  texture.minFilter = texture.magFilter = THREE.LinearFilter;
  texture.generateMipmaps = false;
  texture.needsUpdate = true;
  texture.mapping = THREE.EquirectangularReflectionMapping;
  let saved: { background: THREE.Scene["background"]; environment: THREE.Texture | null } | null = null;
  return {
    apply(scene) {
      saved ??= { background: scene.background, environment: scene.environment };
      scene.background = texture;
      scene.environment = texture;
    },
    clear(scene) {
      if (!saved) return;
      scene.background = saved.background;
      scene.environment = saved.environment;
      saved = null;
    },
    dispose() { texture.dispose(); },
  };
}
