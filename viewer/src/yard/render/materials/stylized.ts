// Stylized tier (UI guide §3.1): a banded diffuse (3 bands, nearest-filtered gradient map) and no
// specular. Loads with three/webgpu, so import it only from the lazy 3D chunk.
import { MeshToonNodeMaterial } from "three/webgpu";
import { fract, positionWorld } from "three/tsl";
import { getSpec } from "./registry.ts";
import type { MaterialTier } from "./registry.ts";
import type { MaterialKind } from "../../catalog/kinds.ts";
import { bandGradient } from "../bands.ts";

const cache = new Map<string, MeshToonNodeMaterial>();

/** One shared material per (kind, tier). Callers must not mutate or dispose it. */
export function getMaterial(kind: MaterialKind | (string & {}), tier: MaterialTier): MeshToonNodeMaterial {
  const key = `${getSpec(kind, tier).aliasOf ?? tier}:${kind}`; // an alias shares its source's material
  let material = cache.get(key);
  if (!material) {
    const spec = getSpec(kind, tier);
    material = new MeshToonNodeMaterial({ color: spec.base, gradientMap: bandGradient() });
    if (spec.opacity !== undefined) { material.opacity = spec.opacity; material.transparent = true; }
    // Same rule as the estimate hatch of M0-04: cut away where fract((x+y+z)*1.6) > 0.62.
    if (spec.hatch) material.maskNode = fract(positionWorld.x.add(positionWorld.y).add(positionWorld.z).mul(1.6)).lessThanEqual(0.62);
    material.userData.kind = kind;
    cache.set(key, material);
  }
  return material;
}
