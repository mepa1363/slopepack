// Stylized tier (UI guide §3.1): a banded diffuse (3 bands, nearest-filtered gradient map) and no
// specular. Loads with three/webgpu, so import it only from the lazy 3D chunk.
import * as THREE from "three";
import { MeshToonNodeMaterial } from "three/webgpu";
import { fract, positionWorld } from "three/tsl";
import { getSpec } from "./registry.ts";
import type { MaterialTier } from "./registry.ts";
import type { MaterialKind } from "../../catalog/kinds.ts";

let gradient: THREE.DataTexture | null = null;
function bands(): THREE.DataTexture {
  if (!gradient) {
    gradient = new THREE.DataTexture(new Uint8Array([110, 110, 110, 255, 180, 180, 180, 255, 255, 255, 255, 255]), 3, 1, THREE.RGBAFormat);
    gradient.minFilter = gradient.magFilter = THREE.NearestFilter;
    gradient.needsUpdate = true;
  }
  return gradient;
}

const cache = new Map<string, MeshToonNodeMaterial>();

/** One shared stylized material per kind (any tier asked for gets it). Callers must not mutate or dispose it. */
export function getMaterial(kind: MaterialKind | (string & {}), _tier: MaterialTier = "stylized"): MeshToonNodeMaterial {
  const key = `stylized:${kind}`; // this module only builds the stylized material; the realistic look swaps by kind (render/look.ts)
  let material = cache.get(key);
  if (!material) {
    const spec = getSpec(kind, "stylized");
    material = new MeshToonNodeMaterial({ color: spec.base, gradientMap: bands() });
    if (spec.opacity !== undefined) { material.opacity = spec.opacity; material.transparent = true; }
    // Same rule as the estimate hatch of M0-04: cut away where fract((x+y+z)*1.6) > 0.62.
    if (spec.hatch) material.maskNode = fract(positionWorld.x.add(positionWorld.y).add(positionWorld.z).mul(1.6)).lessThanEqual(0.62);
    material.userData.kind = kind;
    cache.set(key, material);
  }
  return material;
}
