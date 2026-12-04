// The Stylized <-> Realistic switch (M9-02). One place holds the look; the lazy realistic code (KTX2
// materials, HDRI sky) is injected, so this module imports only three core and Node can test it.
// The switch swaps materials (by `userData.kind`) and the sky. It never reads or writes a light: the
// sun rig, and so the shadow study, is the same in both looks. Resources it loads are disposed when
// the look goes back to stylized, when a newer request supersedes the load, and on dispose().
import * as THREE from "three";
import { DEFAULT_LOOK, type Look } from "./post-plan.ts";

export interface LookMaterials {
  get(kind: string): THREE.Material;
  /** Load texture sets for kinds that appeared after the switch (a rebuilt mesh). */
  load?(kinds: Iterable<string>): Promise<void>;
  dispose?(): void;
}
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
  /**
   * Put the realistic material on kinded meshes added since the switch. A rebuild builds
   * stylized meshes; call this on the next frame. No-op while the look is stylized.
   */
  sync(): void;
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
  const failedKinds = new Set<string>();

  const kindOf = (mesh: THREE.Mesh): string | null => {
    // A per-object estimate carries its hatch on the mesh (scene/massing, render/legacy): keep it.
    if (mesh.userData.hatch === true) return null;
    if (typeof mesh.userData.kind === "string") return mesh.userData.kind;
    const material = mesh.material;
    if (!Array.isArray(material) && typeof material.userData.kind === "string") return material.userData.kind;
    return null;
  };
  const kinded = (): THREE.Mesh[] => {
    const meshes: THREE.Mesh[] = [];
    deps.scene.traverse(o => {
      if (o instanceof THREE.Mesh && !Array.isArray(o.material) && kindOf(o)) meshes.push(o);
    });
    return meshes;
  };
  const adopt = (materials: LookMaterials, meshes: THREE.Mesh[]): void => {
    const live = new Set(meshes);
    for (const mesh of [...originals.keys()]) if (!live.has(mesh)) originals.delete(mesh);
    const missing = new Set<string>();
    for (const mesh of meshes) {
      const kind = kindOf(mesh)!;
      if (failedKinds.has(kind)) continue;
      let material: THREE.Material;
      try { material = materials.get(kind); }
      catch { missing.add(kind); continue; }
      if (mesh.material === material) continue;
      if (!originals.has(mesh)) originals.set(mesh, mesh.material as THREE.Material);
      mesh.material = material;
    }
    if (missing.size === 0 || !materials.load) return;
    const mine = ticket;
    for (const kind of missing) failedKinds.add(kind);
    void materials.load(missing).then(() => {
      if (mine !== ticket || current !== "realistic") return;
      for (const kind of missing) failedKinds.delete(kind);
      adopt(materials, kinded());
      deps.invalidate();
    }, (error: unknown) => {
      console.warn("a rebuilt mesh kept its stylized material", error);
    });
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
    failedKinds.clear();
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
        const meshes = kinded();
        const swaps = meshes.map(mesh => [mesh, materials.value.get(kindOf(mesh)!)] as const);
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
    sync() {
      if (current !== "realistic" || !loaded) return;
      adopt(loaded.materials, kinded());
    },
    dispose() {
      ticket++;
      target = "stylized";
      release();
      current = "stylized";
    },
  };
}
