// Near-field grass (spec §8.3, M5-04): one instanced draw of tapered blades. Where the blades stand is
// decided on the CPU by grass-place.ts (lawn cells only, capped by tier); here a blade is a template
// triangle and two instanced attributes (base, seed), shaped, leaned and swayed in the vertex stage by
// the shared wind field. Loads three/webgpu, so import it dynamically and only when the draft has lawn paint.
import * as THREE from "three";
import { MeshLambertNodeMaterial } from "three/webgpu";
import { attribute, cos, mix, positionGeometry, sin, vec3, vec4 } from "three/tsl";
import { BLADE } from "./grass-place.ts";
import type { BladeSet } from "./grass-place.ts";
import { getSpec } from "./materials/registry.ts";
import { windOffset } from "./wind-node.ts";

/** final: lit blades. id: flat green, for the pixel tests. */
export type GrassView = "final" | "id";

export interface Grass {
  mesh: THREE.Mesh;
  /** Replace the blades; the set may not hold more than `capacity`. */
  set(blades: BladeSet): void;
  setView(view: GrassView): void;
  dispose(): void;
}

export function createGrass(capacity: number, view: GrassView = "final"): Grass {
  const geometry = new THREE.InstancedBufferGeometry();
  const w = BLADE.width / 2;
  geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array([-w, 0, 0, w, 0, 0, 0, BLADE.height, 0]), 3));
  geometry.setAttribute("normal", new THREE.BufferAttribute(new Float32Array([0, 1, 0, 0, 1, 0, 0, 1, 0]), 3));
  const base = new THREE.InstancedBufferAttribute(new Float32Array(capacity * 3), 3);
  const seed = new THREE.InstancedBufferAttribute(new Float32Array(capacity), 1);
  geometry.setAttribute("base", base);
  geometry.setAttribute("seed", seed);
  geometry.instanceCount = 0;

  const material = new MeshLambertNodeMaterial({ side: THREE.DoubleSide });
  const b = attribute("base", "vec3"), s = attribute("seed", "float");
  const hf = positionGeometry.y.div(BLADE.height); // 0 at the root, 1 at the tip
  const angle = s.mul(Math.PI * 2);
  const length = s.mul(7.31).fract().mul(0.6).add(0.7); // 0.7..1.3 of the nominal length is capped below by the lean bound
  const lean = s.mul(3.7).fract().mul(0.6).add(0.4).mul(BLADE.leanMax).mul(hf).mul(hf);
  const c = cos(angle), sn = sin(angle);
  const local = vec3(positionGeometry.x.mul(c).sub(lean.mul(sn)), positionGeometry.y.mul(length.min(1)), positionGeometry.x.mul(sn).add(lean.mul(c)));
  material.positionNode = b.add(local).add(windOffset(b, hf.mul(hf)));
  const dark = new THREE.Color(getSpec("lawn_steep", "stylized").base).multiplyScalar(0.7);
  const light = new THREE.Color(getSpec("lawn_level", "stylized").base);
  const apply = (which: GrassView): void => {
    material.colorNode = mix(vec3(dark.r, dark.g, dark.b), vec3(light.r, light.g, light.b), hf);
    material.outputNode = which === "id" ? vec4(0, 1, 0, 1) : null;
    material.needsUpdate = true;
  };
  apply(view);

  const mesh = new THREE.Mesh(geometry, material);
  mesh.name = "grass";
  mesh.frustumCulled = false; // positions come from the instanced base attribute; the template's bounds say nothing
  mesh.raycast = () => {};
  return {
    mesh,
    set(blades) {
      if (blades.count > capacity) throw new Error(`grass: ${blades.count} blades exceed the capacity ${capacity}`);
      (base.array as Float32Array).set(blades.base);
      (seed.array as Float32Array).set(blades.seed);
      base.needsUpdate = true;
      seed.needsUpdate = true;
      geometry.instanceCount = blades.count;
    },
    setView: apply,
    dispose() {
      geometry.dispose();
      material.dispose();
    },
  };
}
