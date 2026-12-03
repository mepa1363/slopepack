// The bake-off scene (plan M0-05): a 512x512 terrain, house massing, 200 instanced plants of ten
// species, a 50k-blade TSL grass patch, one shadow map and GTAO. It stands in for the owner's lot
// with a synthetic slope so every device draws the same thing; the real lot's terrain follows the
// same height-texture path in M2-01.
import * as THREE from "three";
import { float, hash, instanceIndex, positionLocal, sin, cos, time, vec3 } from "three/tsl";
import { MeshLambertNodeMaterial } from "three/webgpu";
import { createGrass } from "../render/grass";
import { placeBlades } from "../render/grass-place";

export const TERRAIN_CELLS = 512;
export const TERRAIN_SIZE = 100; // metres
export const PLANTS = 200;
export const SPECIES = 10;
export const GRASS_BLADES = 50_000;
export const GRASS_PATCH = 24; // metres, centred in front of the house
export const SHADOW_MAP = 2048;

/** Ground height: a 20 % slope along z with a gentle swell. Matches `groundNode` below. */
export const groundHeight = (x: number, z: number): number => 0.2 * z + 0.6 * Math.sin(0.15 * x) * Math.cos(0.12 * z);

export function buildTerrain(): THREE.Mesh {
  const geometry = new THREE.PlaneGeometry(TERRAIN_SIZE, TERRAIN_SIZE, TERRAIN_CELLS - 1, TERRAIN_CELLS - 1);
  geometry.rotateX(-Math.PI / 2);
  const position = geometry.getAttribute("position");
  for (let i = 0; i < position.count; i++) position.setY(i, groundHeight(position.getX(i), position.getZ(i)));
  geometry.computeVertexNormals();
  const mesh = new THREE.Mesh(geometry, new THREE.MeshLambertMaterial({ color: 0x86a86b }));
  mesh.receiveShadow = true;
  return mesh;
}

export function buildHouse(): THREE.Group {
  const group = new THREE.Group();
  const walls = new THREE.Mesh(new THREE.BoxGeometry(10, 5, 8), new THREE.MeshLambertMaterial({ color: 0xc9b99a }));
  const roof = new THREE.Mesh(new THREE.ConeGeometry(7.5, 3, 4), new THREE.MeshLambertMaterial({ color: 0x7a5c48 }));
  roof.rotation.y = Math.PI / 4;
  roof.position.y = 4;
  walls.position.y = 2.5;
  walls.castShadow = roof.castShadow = true;
  group.add(walls, roof);
  group.position.set(0, groundHeight(0, -10), -10);
  return group;
}

/** Ten species, twenty plants each, one InstancedMesh per species (ten draw calls). */
export function buildPlants(): THREE.Group {
  const group = new THREE.Group();
  const per = PLANTS / SPECIES;
  const geometries = [
    new THREE.IcosahedronGeometry(1, 1), new THREE.ConeGeometry(0.9, 2.4, 10), new THREE.SphereGeometry(0.8, 12, 8),
    new THREE.CylinderGeometry(0.4, 0.7, 1.6, 10), new THREE.IcosahedronGeometry(0.7, 0), new THREE.ConeGeometry(0.6, 1.4, 8),
    new THREE.SphereGeometry(1.2, 14, 10), new THREE.OctahedronGeometry(0.9, 1), new THREE.CapsuleGeometry(0.4, 1.2, 4, 8),
    new THREE.DodecahedronGeometry(0.9, 0),
  ];
  const matrix = new THREE.Matrix4();
  for (let s = 0; s < SPECIES; s++) {
    const mesh = new THREE.InstancedMesh(geometries[s], new THREE.MeshLambertMaterial({ color: new THREE.Color().setHSL(0.25 + s * 0.015, 0.5, 0.28 + s * 0.02) }), per);
    for (let i = 0; i < per; i++) {
      // A fixed pattern, not Math.random, so every device draws the same yard.
      const a = (s * per + i) * 2.399963, r = 6 + 34 * Math.sqrt(((s * per + i) % 97) / 97);
      const x = Math.cos(a) * r, z = Math.sin(a) * r;
      const scale = 0.8 + ((i * 7 + s * 3) % 10) / 12;
      matrix.compose(new THREE.Vector3(x, groundHeight(x, z) + scale, z), new THREE.Quaternion(), new THREE.Vector3(scale, scale, scale));
      mesh.setMatrixAt(i, matrix);
    }
    mesh.castShadow = true;
    group.add(mesh);
  }
  return group;
}

/** 50k blades placed and swayed entirely on the GPU: positions come from a hash of the instance index. */
export function buildGrass(blades: number = GRASS_BLADES): THREE.InstancedMesh {
  const blade = new THREE.BufferGeometry();
  blade.setAttribute("position", new THREE.Float32BufferAttribute([-0.5, 0, 0, 0.5, 0, 0, 0, 1, 0], 3));
  const material = new MeshLambertNodeMaterial({ color: 0x5f9a45, side: THREE.DoubleSide });
  const gx = hash(instanceIndex).sub(0.5).mul(GRASS_PATCH);
  const gz = hash(instanceIndex.add(7919)).sub(0.5).mul(GRASS_PATCH).add(8);
  const groundNode = gz.mul(0.2).add(sin(gx.mul(0.15)).mul(cos(gz.mul(0.12))).mul(0.6));
  const height = hash(instanceIndex.add(104729)).mul(0.25).add(0.25);
  const sway = sin(time.mul(2).add(gx)).mul(positionLocal.y).mul(0.08);
  material.positionNode = vec3(gx, groundNode, gz).add(vec3(positionLocal.x.mul(0.05).add(sway), positionLocal.y.mul(height), float(0)));
  const mesh = new THREE.InstancedMesh(blade, material, blades);
  const identity = new THREE.Matrix4();
  for (let i = 0; i < blades; i++) mesh.setMatrixAt(i, identity);
  mesh.frustumCulled = false;
  return mesh;
}

export function buildSun(): THREE.DirectionalLight {
  const sun = new THREE.DirectionalLight(0xfff2d6, 2.2);
  sun.position.set(30, 40, 20);
  sun.castShadow = true;
  sun.shadow.mapSize.set(SHADOW_MAP, SHADOW_MAP);
  const cam = sun.shadow.camera;
  cam.left = cam.bottom = -TERRAIN_SIZE / 2;
  cam.right = cam.top = TERRAIN_SIZE / 2;
  cam.near = 1;
  cam.far = 160;
  sun.shadow.bias = -0.0005;
  return sun;
}

/**
 * The real Yard Designer grass (M5-04) in place of the synthetic patch: blades placed on the CPU by
 * `placeBlades` around a point in front of the house (scene z = +8, clear of its footprint), over the same synthetic ground. The whole disk is
 * lawn, the worst case for load (the blade count is the full tier cap). The wind clock is `windUniforms.time`.
 */
export function buildYardGrass(cap: number, radiusM: number): { mesh: THREE.Object3D; placed: number } {
  const set = placeBlades({
    lawnAt: () => true, centreE: 0, centreN: -8, radiusM, cap, originE: 0, originN: 0,
    groundAt: (east, north) => groundHeight(east, -north), // scene z is minus north
  });
  const grass = createGrass(cap);
  grass.set(set);
  return { mesh: grass.mesh, placed: set.count };
}
