// CPU height mirror (spec §8.2): the terrain as a triangle mesh with a BVH, for picking and for
// draping things on the ground. It is NOT where numbers come from: heights, slopes and volumes are
// read from the full-resolution Terrain (provenance rule). Same triangles as scene.ts buildTerrain
// (the b-d diagonal), so a pick agrees with measuredMeshHeightAt. Loaded lazily (three-mesh-bvh).
import * as THREE from "three";
import { MeshBVH } from "three-mesh-bvh";
import type { Terrain } from "../../pack.ts";

export interface GroundMirror {
  geometry: THREE.BufferGeometry;
  bvh: MeshBVH;
}

/** A point on the ground: east and north in projected metres, h in metres above the pack origin. */
export interface GroundHit { x: number; y: number; h: number }

export function buildGroundMirror(t: Terrain): GroundMirror {
  const n = t.width * t.height;
  const pos = new Float32Array(n * 3);
  for (let r = 0; r < t.height; r++) {
    for (let c = 0; c < t.width; c++) {
      const i = r * t.width + c;
      pos[i * 3] = t.x0 + c * t.cell;
      pos[i * 3 + 1] = Number.isFinite(t.z[i]!) ? t.z[i]! : 0;
      pos[i * 3 + 2] = -(t.y0 - r * t.cell);
    }
  }
  const ok = (k: number): boolean => Number.isFinite(t.z[k]!) && t.status[k]! > 0;
  const index: number[] = [];
  for (let r = 0; r < t.height - 1; r++) {
    for (let c = 0; c < t.width - 1; c++) {
      const a = r * t.width + c, b = a + 1, d = a + t.width, e = d + 1;
      if (ok(a) && ok(b) && ok(d) && ok(e)) index.push(a, d, b, b, d, e);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  geometry.setIndex(new THREE.BufferAttribute(new Uint32Array(index), 1));
  return { geometry, bvh: new MeshBVH(geometry) };
}

const toGround = (p: THREE.Vector3): GroundHit => ({ x: p.x, y: -p.z, h: p.y });

export function pickGround(
  mirror: GroundMirror, origin: { x: number; y: number; z: number }, direction: { x: number; y: number; z: number },
): GroundHit | null {
  const ray = new THREE.Ray(new THREE.Vector3(origin.x, origin.y, origin.z),
    new THREE.Vector3(direction.x, direction.y, direction.z).normalize());
  const hit = mirror.bvh.raycastFirst(ray, THREE.DoubleSide);
  return hit ? toGround(hit.point) : null;
}

/** Straight down at (east, north). Null where the ground has no data or the point is off the grid. */
export function pickDown(mirror: GroundMirror, east: number, north: number): GroundHit | null {
  return pickGround(mirror, { x: east, y: 1e4, z: -north }, { x: 0, y: -1, z: 0 });
}


// One mirror per Terrain: the scene is rebuilt on every layer toggle and view switch, and a pick made
// right after a rebuild must not wait for a new BVH (spec §8.2: the previous BVH is used until ready).
const mirrors = new WeakMap<Terrain, GroundMirror>();

export function groundMirrorFor(t: Terrain): GroundMirror {
  let mirror = mirrors.get(t);
  if (!mirror) { mirror = buildGroundMirror(t); mirrors.set(t, mirror); }
  return mirror;
}
