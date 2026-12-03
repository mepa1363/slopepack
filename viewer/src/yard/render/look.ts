// The Stylized <-> Realistic switch (M9-02). One place holds the look; the lazy realistic code (KTX2
// materials, HDRI sky) is injected, so this module imports only three core and Node can test it.
// The switch swaps materials (by `userData.kind`) and the sky. It never reads or writes a light: the
// sun rig, and so the shadow study, is the same in both looks.
import * as THREE from "three";
import { DEFAULT_LOOK, type Look } from "./post-plan.ts";

export interface LookDeps {
  scene: THREE.Scene;
  invalidate(): void;
  /** Loads the realistic materials (lazy import of materials/realistic.ts). */
  loadMaterials(): Promise<{ get(kind: string): THREE.Material }>;
  /** Loads the HDRI sky (lazy import of sky.ts). */
  loadSky(): Promise<{ apply(scene: THREE.Scene): void; clear(scene: THREE.Scene): void }>;
}

export interface LookSwitch {
  readonly current: Look;
  /** Resolves when the look is applied. A failed load rejects and leaves the previous look in place. */
  set(look: Look): Promise<void>;
}

export function createLook(deps: LookDeps, initial: Look = DEFAULT_LOOK): LookSwitch {
  if (initial !== "stylized") throw new Error("a scene starts stylized; call set() for the realistic look");
  let current: Look = initial;
  let ticket = 0;
  const originals = new Map<THREE.Mesh, THREE.Material>();
  let sky: Awaited<ReturnType<LookDeps["loadSky"]>> | null = null;

  const eachKinded = (fn: (mesh: THREE.Mesh) => void): void =>
    deps.scene.traverse(o => {
      if (!(o instanceof THREE.Mesh) || Array.isArray(o.material) || typeof o.userData.kind !== "string") return;
      // A per-object estimate carries its hatch on its own material (scene/massing, render/legacy): keep it.
      if (o.userData.hatch) return;
      fn(o);
    });

  return {
    get current() { return current; },
    async set(look) {
      if (look === current) return;
      const mine = ++ticket;
      if (look === "realistic") {
        const [materials, loaded] = await Promise.all([deps.loadMaterials(), deps.loadSky()]);
        if (mine !== ticket) return; // a later call won
        eachKinded(mesh => {
          if (!originals.has(mesh)) originals.set(mesh, mesh.material as THREE.Material);
          mesh.material = materials.get(mesh.userData.kind as string);
        });
        sky = loaded;
        loaded.apply(deps.scene);
      } else {
        for (const [mesh, original] of originals) mesh.material = original;
        originals.clear();
        sky?.clear(deps.scene);
        sky = null;
      }
      current = look;
      deps.invalidate();
    },
  };
}
