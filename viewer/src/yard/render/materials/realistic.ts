// Realistic tier (M9-01): metal-rough PBR with KTX2 texture sets. Lazy only: it pulls in three's
// KTX2Loader, so import it with `await import(...)` and only when the owner turns the realistic look on.
// Textures are projected triplanar in world space (scale 1/repeatM), so a surface needs no UVs.
import * as THREE from "three";
import { MeshStandardNodeMaterial } from "three/webgpu";
import { cameraViewMatrix, float, fract, max, normalWorld, normalWorldGeometry, positionWorld, sign, texture, triplanarTexture, vec3 } from "three/tsl";
import { KTX2Loader } from "three/examples/jsm/loaders/KTX2Loader.js";
import type { WebGPURenderer } from "three/webgpu";
import { SET_REFERENCE, getSpec } from "./registry.ts";
import type { TextureSet } from "./registry.ts";
import type { MaterialKind } from "../../catalog/kinds.ts";

const FILES = import.meta.glob("../../../../../assets/textures/realistic/**/*.ktx2", { eager: true, query: "?url", import: "default" }) as Record<string, string>;

export function textureUrl(res: "1k" | "2k", set: TextureSet, map: "color" | "normal" | "orm"): string {
  const suffix = `/textures/realistic/${res}/${set}_${map}.ktx2`;
  const hit = Object.keys(FILES).find(k => k.endsWith(suffix));
  if (!hit) throw new Error(`no texture file for ${set}_${map} at ${res}`);
  return FILES[hit];
}

type MapName = "color" | "orm" | "normal";

export interface RealisticMaterials {
  /** Load the texture sets these kinds use (only those: 2k sets are tens of MB of GPU memory). */
  load(kinds: Iterable<MaterialKind | (string & {})>): Promise<void>;
  /** One shared material per kind; its set must be loaded. Callers must not mutate or dispose it. */
  get(kind: MaterialKind | (string & {})): MeshStandardNodeMaterial;
  /** The loaded texture of a set, for tests and disposal accounting. */
  texture(set: TextureSet, map: MapName): THREE.Texture;
  dispose(): void;
}

// Colour, ORM and a per-axis normal. three's normalMap() needs mesh UVs, which this projection does not
// have, so the normal is blended from the YZ, ZX and XY samples (triplanar-normal.ts is that blend).
// The GPU shading that results has not been measured on a device.

/** View-space normal from one normal map, blended per axis. Same swizzle as `triplanarAxisNormal`. */
function triplanarNormal(tex: THREE.Texture, repeatM: number) {
  const n = normalWorldGeometry;
  const w = n.abs();
  const scale = float(1 / repeatM);
  const sum = max(w.x.add(w.y).add(w.z), float(1e-8));
  const p = positionWorld.mul(scale);
  const unpack = (uv: typeof p.yz) => texture(tex, uv).rgb.mul(2).sub(1);
  const sx = unpack(p.yz), sy = unpack(p.zx), sz = unpack(p.xy);
  const axisX = vec3(sign(n.x).mul(sx.z), sx.x, sx.y);
  const axisY = vec3(sy.y, sign(n.y).mul(sy.z), sy.x);
  const axisZ = vec3(sz.x, sz.y, sign(n.z).mul(sz.z));
  const blended = axisX.mul(w.x.div(sum)).add(axisY.mul(w.y.div(sum))).add(axisZ.mul(w.z.div(sum))).normalize();
  return blended.transformNormalByViewMatrix(cameraViewMatrix);
}

/** `renderer` must be initialised (its backend decides the GPU texture formats the loader can use). */
export function createRealisticMaterials(renderer: WebGPURenderer, res: "1k" | "2k"): RealisticMaterials {
  const loader = new KTX2Loader();
  loader.setTranscoderPath(import.meta.env.DEV ? "/node_modules/three/examples/jsm/libs/basis/" : new URL("./", import.meta.url).href);
  loader.detectSupport(renderer);

  // The loader sets each texture's colour space from the file's data format descriptor (sRGB colour, linear ORM).
  const textures = new Map<string, THREE.Texture>();
  const loadOne = async (set: TextureSet, map: MapName): Promise<void> => {
    const key = `${set}_${map}`;
    if (textures.has(key)) return;
    const tex = await loader.loadAsync(textureUrl(res, set, map));
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    textures.set(key, tex);
  };

  const cache = new Map<string, MeshStandardNodeMaterial>();
  const api: RealisticMaterials = {
    async load(kinds) {
      const sets = new Set<TextureSet>();
      for (const kind of kinds) { const spec = getSpec(kind, "realistic"); if (spec.maps) sets.add(spec.maps.set); }
      try {
        await Promise.all([...sets].flatMap(set => (["color", "orm", "normal"] as const).map(map => loadOne(set, map))));
      } catch (error) {
        api.dispose(); // do not leak the textures that did load, or the worker pool
        throw error;
      }
    },
    texture(set, map) {
      const tex = textures.get(`${set}_${map}`);
      if (!tex) throw new Error(`texture ${set}_${map} is not loaded`);
      return tex;
    },
    get(kind) {
      let material = cache.get(kind);
      if (!material) {
        const spec = getSpec(kind, "realistic");
        material = new MeshStandardNodeMaterial({ color: spec.base, roughness: spec.roughness, metalness: spec.metalness });
        if (spec.maps) {
          const scale = float(1 / spec.maps.repeatM);
          const sample = (map: MapName) => triplanarTexture(texture(api.texture(spec.maps!.set, map)), null, null, scale, positionWorld, normalWorld);
          // Tint the albedo by this kind's base over the set's reference, so classes that share a set stay distinct.
          const ref = new THREE.Color(SET_REFERENCE[spec.maps.set]), base = new THREE.Color(spec.base);
          material.colorNode = sample("color").rgb.mul(vec3(base.r / ref.r, base.g / ref.g, base.b / ref.b));
          const orm = sample("orm"); // R occlusion, G roughness, B metalness (glTF packing, absolute values)
          material.aoNode = orm.r;
          material.roughnessNode = orm.g;
          material.metalnessNode = orm.b.mul(spec.metalness);
          material.normalNode = triplanarNormal(api.texture(spec.maps.set, "normal"), spec.maps.repeatM);
        }
        // SSR on pavers only. The material's `mrtNode` cannot be set here: outside an MRT scene pass it leaves draw
        // buffers without outputs and nothing draws. post.ts sets it when it builds the SSR pass (see userData.ssr).
        if (spec.ssr) material.userData.ssr = true;
        if (spec.opacity !== undefined) { material.opacity = spec.opacity; material.transparent = true; }
        // Same rule as the estimate hatch of M0-04: cut away where fract((x+y+z)*1.6) > 0.62. The registry carries
        // `hatch` for kinds that are always estimates; per-object estimates are applied by the caller (scene/massing).
        if (spec.hatch) material.maskNode = fract(positionWorld.x.add(positionWorld.y).add(positionWorld.z).mul(1.6)).lessThanEqual(0.62);
        material.userData.kind = kind;
        cache.set(kind, material);
      }
      return material;
    },
    dispose() {
      for (const m of cache.values()) m.dispose();
      for (const t of textures.values()) t.dispose();
      cache.clear(); textures.clear();
      loader.dispose();
    },
  };
  return api;
}
