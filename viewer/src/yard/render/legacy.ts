// Temporary bridge (deleted when M2-03 ports massing): WebGPURenderer ignores `onBeforeCompile`
// and draws every point 1 px wide, so two things the Studio scene relies on are rebuilt here as
// node materials after the scene is assembled. Kept out of massing.ts so the initial chunk
// never imports three/webgpu.
import * as THREE from "three";
import { InstancedBufferAttribute } from "three";
import { MeshLambertNodeMaterial, PointsNodeMaterial, Sprite } from "three/webgpu";
import { float, fract, instancedBufferAttribute, positionWorld } from "three/tsl";

/** Same rule as the old GLSL: the estimate is cut away where fract((x+y+z)*1.6) > 0.62. */
function hatched(source: THREE.MeshLambertMaterial): MeshLambertNodeMaterial {
  const material = new MeshLambertNodeMaterial({
    color: source.color, opacity: source.opacity, transparent: source.transparent,
    side: source.side, depthWrite: source.depthWrite,
  });
  material.maskNode = fract(positionWorld.x.add(positionWorld.y).add(positionWorld.z).mul(1.6)).lessThanEqual(0.62);
  material.userData.hatch = true;
  return material;
}

const isNodeMaterial = (m: THREE.Material): boolean => (m as { isNodeMaterial?: boolean }).isNodeMaterial === true;

function upgradeMaterial(material: THREE.Material): THREE.Material {
  if (!material.userData.hatch || isNodeMaterial(material)) return material;
  const next = hatched(material as THREE.MeshLambertMaterial);
  material.dispose();
  return next;
}

function sprites(points: THREE.Points, material: THREE.PointsMaterial): Sprite {
  const position = points.geometry.getAttribute("position");
  const count = position.count;
  const copy = new InstancedBufferAttribute(new Float32Array(position.array), 3);
  const sprite = new Sprite(new PointsNodeMaterial({
    color: material.color, sizeAttenuation: false,
    positionNode: instancedBufferAttribute(copy), sizeNode: float(material.size),
  }));
  sprite.count = count;
  sprite.name = points.name;
  sprite.visible = points.visible;
  sprite.renderOrder = points.renderOrder;
  sprite.frustumCulled = false;
  return sprite;
}

/**
 * Rebuild what WebGPURenderer cannot draw. A hatched estimate that is left as a plain translucent
 * material would read as measured, so any hatched material this pass cannot upgrade is an error.
 */
export function upgradeLegacy(root: THREE.Object3D): void {
  const swaps: [THREE.Points, Sprite | null][] = [];
  root.traverse(object => {
    if (object instanceof THREE.Mesh) {
      object.material = Array.isArray(object.material) ? object.material.map(upgradeMaterial) : upgradeMaterial(object.material);
    } else if (object instanceof THREE.Points && object.material instanceof THREE.PointsMaterial && object.material.size > 1) {
      const count = object.geometry.getAttribute("position").count;
      swaps.push([object, count > 0 ? sprites(object, object.material) : null]);
    }
  });
  for (const [points, sprite] of swaps) {
    const parent = points.parent;
    if (!parent) continue;
    if (sprite) parent.add(sprite);
    parent.remove(points);
    points.geometry.dispose();
    (points.material as THREE.Material).dispose();
  }
  root.traverse(object => {
    const materials = (object as THREE.Mesh).material;
    for (const m of Array.isArray(materials) ? materials : materials ? [materials] : []) {
      if (m.userData.hatch && !isNodeMaterial(m)) throw new Error(`hatched material on a ${object.type} was not upgraded`);
    }
  });
}
