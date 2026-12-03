// Realistic tier (M9-01): metal-rough PBR with KTX2 texture sets. Lazy only: it pulls in three's
// KTX2Loader, so import it with `await import(...)` and only when the owner turns the realistic look on.
// Textures are projected triplanar in world space (scale 1/repeatM), so a surface needs no UVs.
import * as THREE from "three";
import { MeshStandardNodeMaterial } from "three/webgpu";
import { fract, normalMap, normalWorld, positionWorld, texture, triplanarTexture, vec3, float } from "three/tsl";
import { KTX2Loader } from "three/examples/jsm/loaders/KTX2Loader.js";
import type { WebGPURenderer } from "three/webgpu";
import { allKinds, getSpec } from "./registry.ts";
import type { TextureSet } from "./registry.ts";
import type { MaterialKind } from "../../catalog/kinds.ts";

const FILES = import.meta.glob("../../../../../assets/yard/realistic/**/*.ktx2", { eager: true, query: "?url", import: "default" }) as Record<string, string>;

export function textureUrl(res: "1k" | "2k", set: TextureSet, map: "color" | "normal" | "orm"): string {
  const suffix = `/yard/realistic/${res}/${set}_${map}.ktx2`;
  const hit = Object.keys(FILES).find(k => k.endsWith(suffix));
  if (!hit) throw new Error(`no texture file for ${set}_${map} at ${res}`);
  return FILES[hit];
}

export interface RealisticMaterials {
  /** One shared material per kind. Callers must not mutate or dispose it. */
  get(kind: MaterialKind | (string & {})): MeshStandardNodeMaterial;
  /** The loaded texture of a set, for tests and disposal accounting. */
  texture(set: TextureSet, map: "color" | "normal" | "orm"): THREE.Texture;
  dispose(): void;
}

/** `renderer` must be initialised (its backend decides the GPU texture formats the loader can use). */
export async function createRealisticMaterials(renderer: WebGPURenderer, res: "1k" | "2k"): Promise<RealisticMaterials> {
  const loader = new KTX2Loader();
  loader.setTranscoderPath(import.meta.env.DEV ? "/node_modules/three/examples/jsm/libs/basis/" : new URL("./", import.meta.url).href);
  loader.detectSupport(renderer);

  const textures = new Map<string, THREE.Texture>();
  const load = async (set: TextureSet, map: "color" | "normal" | "orm"): Promise<THREE.Texture> => {
    const key = `${set}_${map}`;
    let tex = textures.get(key);
    if (!tex) {
      tex = await loader.loadAsync(textureUrl(res, set, map));
      tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
      tex.colorSpace = map === "color" ? THREE.SRGBColorSpace : THREE.NoColorSpace;
      textures.set(key, tex);
    }
    return tex;
  };

  // Load every set the registry names before building, so get() stays synchronous.
  const sets = new Set<TextureSet>();
  for (const kind of allKinds()) {
    const spec = getSpec(kind, "realistic");
    if (spec.maps) sets.add(spec.maps.set);
  }
  await Promise.all([...sets].flatMap(set => (["color", "normal", "orm"] as const).map(map => load(set, map))));

  const cache = new Map<string, MeshStandardNodeMaterial>();
  return {
    texture: (set, map) => textures.get(`${set}_${map}`)!,
    get(kind) {
      let material = cache.get(kind);
      if (!material) {
        const spec = getSpec(kind, "realistic");
        material = new MeshStandardNodeMaterial({ color: spec.base, roughness: spec.roughness, metalness: spec.metalness });
        if (spec.maps) {
          const scale = float(1 / spec.maps.repeatM);
          const sample = (map: "color" | "normal" | "orm") =>
            triplanarTexture(texture(textures.get(`${spec.maps!.set}_${map}`)!), null, null, scale, positionWorld, normalWorld);
          material.colorNode = sample("color").rgb;
          material.normalNode = normalMap(vec3(sample("normal").rgb));
          const orm = sample("orm"); // R occlusion, G roughness, B metalness (glTF packing)
          material.aoNode = orm.r;
          material.roughnessNode = orm.g.mul(spec.roughness);
          material.metalnessNode = orm.b.mul(spec.metalness);
        }
        if (spec.opacity !== undefined) { material.opacity = spec.opacity; material.transparent = true; }
        // Same rule as the estimate hatch of M0-04: cut away where fract((x+y+z)*1.6) > 0.62.
        if (spec.hatch) material.maskNode = fract(positionWorld.x.add(positionWorld.y).add(positionWorld.z).mul(1.6)).lessThanEqual(0.62);
        material.userData.kind = kind;
        cache.set(kind, material);
      }
      return material;
    },
    dispose() {
      for (const m of cache.values()) m.dispose();
      for (const t of textures.values()) t.dispose();
      loader.dispose();
    },
  };
}
