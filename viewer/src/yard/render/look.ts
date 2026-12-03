// The Stylized <-> Realistic switch (M9-02). One place holds the look; the lazy realistic code (KTX2
// materials, HDRI sky) is injected, so this module imports only three core and Node can test it.
// The switch swaps materials (by `userData.kind`) and the sky. It never reads or writes a light: the
// sun rig, and so the shadow study, is the same in both looks. Resources it loads are disposed when
// the look goes back to stylized, when a newer request supersedes the load, and on dispose().
import * as THREE from "three";
import { DEFAULT_LOOK, type Look } from "./post-plan.ts";

export interface LookMaterials { get(kind: string): THREE.Material; dispose?(): void }
export interface LookSky { apply(scene: THREE.Scene): void; clear(scene: THREE.Scene): void; dispose?(): void }

export interface LookDeps {
  scene: THREE.Scene;
  invalidate(): void;
  /** Loads the realistic materials (lazy import of materials/realistic.ts). */
  loadMaterials(): Promise<LookMaterials>;
  /** Loads the HDRI sky (lazy import of sky.ts). */
  loadSky(): Promise<LookSky>;
}

export interface LookSwitch {
  /** The look on screen. */
  readonly current: Look;
  /**
   * Resolves when the look is applied. A failed load rejects and leaves the previous look in place. A call
   * that a later call supersedes resolves without applying anything. Call before `post.enableRealistic()`.
   */
  set(look: Look): Promise<void>;
  /** Back to stylized, and release the realistic resources. */
  dispose(): void;
}

export function createLook(deps: LookDeps, initial: Look = DEFAULT_LOOK): LookSwitch {
  if (initial !== "stylized") throw new Error("a scene starts stylized; call set() for the realistic look");
  let current: Look = initial;
  let target: Look = initial; // the latest request, which may still be loading
  let ticket = 0;
  const originals = new Map<THREE.Mesh, THREE.Material>();
  let loaded: { materials: LookMaterials; sky: LookSky } | null = null;

  const kinded = (): THREE.Mesh[] => {
    const meshes: THREE.Mesh[] = [];
    deps.scene.traverse(o => {
      if (!(o instanceof THREE.Mesh) || Array.isArray(o.material) || typeof o.userData.kind !== "string") return;
      // A per-object estimate carries its hatch on its own material (scene/massing, render/legacy): keep it.
      if (!o.userData.hatch) meshes.push(o);
    });
    return meshes;
  };
  const release = (): void => {
    for (const [mesh, original] of originals) mesh.material = original;
    originals.clear();
    if (loaded) {
      loaded.sky.clear(deps.scene);
      loaded.sky.dispose?.();
      loaded.materials.dispose?.();
      loaded = null;
    }
  };

  return {
    get current() { return current; },
    async set(look) {
      if (look === target) return;
      const mine = ++ticket;
      target = look;
      if (look === "stylized") {
        release();
        current = look;
        deps.invalidate();
        return;
      }
      const [materials, sky] = await Promise.allSettled([deps.loadMaterials(), deps.loadSky()]);
      const give = (): void => {
        if (materials.status === "fulfilled") materials.value.dispose?.();
        if (sky.status === "fulfilled") sky.value.dispose?.();
      };
      if (mine !== ticket) { give(); return; } // a later call won
      if (materials.status === "rejected" || sky.status === "rejected") {
        give();
        target = current;
        throw materials.status === "rejected" ? materials.reason : (sky as PromiseRejectedResult).reason;
      }
      try {
        // Resolve every material before assigning any, so a lookup that throws leaves no mesh swapped.
        const swaps = kinded().map(mesh => [mesh, materials.value.get(mesh.userData.kind as string)] as const);
        for (const [mesh, material] of swaps) {
          if (!originals.has(mesh)) originals.set(mesh, mesh.material as THREE.Material);
          mesh.material = material;
        }
      } catch (error) {
        give();
        target = current;
        throw error;
      }
      loaded = { materials: materials.value, sky: sky.value };
      sky.value.apply(deps.scene);
      current = look;
      deps.invalidate();
    },
    dispose() {
      ticket++;
      target = "stylized";
      release();
      current = "stylized";
    },
  };
}
