// The three diffuse bands of the stylized tier (UI guide §3.1): a 3 x 1 nearest-filtered gradient
// map, shared by every banded material (the registry's, the terrain's, the upgraded Studio meshes).
import * as THREE from "three";

let gradient: THREE.DataTexture | null = null;

export function bandGradient(): THREE.DataTexture {
  if (!gradient) {
    gradient = new THREE.DataTexture(new Uint8Array([110, 110, 110, 255, 180, 180, 180, 255, 255, 255, 255, 255]), 3, 1, THREE.RGBAFormat);
    gradient.minFilter = gradient.magFilter = THREE.NearestFilter;
    gradient.needsUpdate = true;
  }
  return gradient;
}
