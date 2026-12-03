// GPU terrain (spec §8.2, M2-01): a flat grid whose heights come from a float texture, read in the
// vertex stage with textureLoad (no filtering: float32 filtering is optional on WebGPU). The grid is
// capped per tier, so a big lot is a decimated triangulation of real samples (every vertex IS a
// source cell, never an interpolated one). Numbers never come from this mesh: they come from the
// full-resolution Terrain, and picking uses the CPU mirror in interact/raycast.ts.
import * as THREE from "three";
import { MeshToonNodeMaterial } from "three/webgpu";
import { bandGradient } from "./bands.ts";
import { attribute, float, ivec2, positionLocal, textureLoad, vec3 } from "three/tsl";
import type { Terrain } from "../../pack.ts";
import { slopeColor } from "../../scene.ts";
import { planTerrainGrid } from "./terrain-grid.ts";

export interface GpuTerrain {
  mesh: THREE.Mesh;
  /** Grid vertices per side actually drawn. */
  grid: { nx: number; ny: number };
  /** Replace every height (M3 live grading). Texture only: M3 must also refresh normals, bounds and the no-data index. */
  setHeights(z: Float32Array): void;
  /**
   * Draw an RGBA8 overlay (one texel per source cell, width x height x 4, alpha 0 = none) over the terrain, unlit so the
   * pixels equal the palette. Null clears it. M3-10: slope classes, cut/fill.
   */
  setOverlay(rgba: Uint8Array | null): void;
  dispose(): void;
}

export function buildGpuTerrain(t: Terrain, capPerSide: number): GpuTerrain {
  const plan = planTerrainGrid(t.width, t.height, capPerSide);
  const { nx, ny, cols, rows } = plan;
  const finite = (k: number): boolean => Number.isFinite(t.z[k]!) && t.status[k]! > 0;

  const slopePct = new Float32Array(nx * ny);
  const position = new Float32Array(nx * ny * 3), texel = new Float32Array(nx * ny * 2), color = new Float32Array(nx * ny * 3);
  const flat = new Float32Array(nx * ny * 3); // positions with real heights, for the normals only
  let lo = Infinity, hi = -Infinity;
  for (let j = 0; j < ny; j++) {
    for (let i = 0; i < nx; i++) {
      const v = j * nx + i, c = cols[i]!, r = rows[j]!, k = r * t.width + c;
      const east = t.x0 + c * t.cell, north = t.y0 - r * t.cell;
      const h = Number.isFinite(t.z[k]!) ? t.z[k]! : 0;
      position.set([east, 0, -north], v * 3);
      flat.set([east, h, -north], v * 3);
      texel.set([c, r], v * 2);
      let [cr, cg, cb] = slopeColor(t.slope[k]!);
      if (t.deriveStatus[k] === 2) {
        // inferred: wash out toward grey so it cannot be read as measured terrain (as scene.ts does)
        const g = (cr + cg + cb) / 3;
        [cr, cg, cb] = [0.5 * cr + 0.5 * g, 0.5 * cg + 0.5 * g, 0.5 * cb + 0.5 * g + 0.08];
      }
      color.set([cr, cg, cb], v * 3);
      slopePct[v] = Number.isFinite(t.slope[k]!) ? t.slope[k]! : 0;
      if (finite(k)) { lo = Math.min(lo, h); hi = Math.max(hi, h); }
    }
  }
  const index: number[] = [];
  // A quad is drawn only if every source cell in its span has data. When the grid is decimated a quad
  // covers several cells, and bridging a hole between two good corners would draw ground where there is none.
  const spanOk = (i: number, j: number): boolean => {
    for (let r = rows[j]!; r <= rows[j + 1]!; r++)
      for (let c = cols[i]!; c <= cols[i + 1]!; c++) if (!finite(r * t.width + c)) return false;
    return true;
  };
  for (let j = 0; j < ny - 1; j++) {
    for (let i = 0; i < nx - 1; i++) {
      const a = j * nx + i, b = a + 1, d = a + nx, e = d + 1;
      if (spanOk(i, j)) index.push(a, d, b, b, d, e);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(flat, 3));
  geometry.setIndex(new THREE.BufferAttribute(new Uint32Array(index), 1));
  geometry.computeVertexNormals(); // from the real heights; the displaced positions below are flat
  geometry.setAttribute("position", new THREE.BufferAttribute(position, 3));
  geometry.setAttribute("color", new THREE.BufferAttribute(color, 3));
  geometry.setAttribute("texel", new THREE.BufferAttribute(texel, 2));
  geometry.setAttribute("slope", new THREE.BufferAttribute(slopePct, 1)); // derived slope in percent (paint splat, M5-03)
  if (!Number.isFinite(lo)) { lo = 0; hi = 0; }
  // The displaced mesh is taller than its flat positions: tell the culler where it really is.
  geometry.boundingBox = new THREE.Box3(
    new THREE.Vector3(t.x0, lo, -t.y0), new THREE.Vector3(t.x0 + (t.width - 1) * t.cell, hi, -(t.y0 - (t.height - 1) * t.cell)));
  geometry.boundingSphere = geometry.boundingBox.getBoundingSphere(new THREE.Sphere());

  const heights = new THREE.DataTexture(new Float32Array(t.width * t.height), t.width, t.height, THREE.RedFormat, THREE.FloatType);
  heights.minFilter = heights.magFilter = THREE.NearestFilter;
  const setHeights = (z: Float32Array): void => {
    if (z.length !== t.width * t.height) throw new Error("setHeights: the height array does not match the terrain size");
    const data = heights.image.data as Float32Array;
    for (let k = 0; k < z.length; k++) data[k] = Number.isFinite(z[k]!) ? z[k]! : 0;
    heights.needsUpdate = true;
  };
  setHeights(t.z);

  const overlayData = new Uint8Array(t.width * t.height * 4); // alpha 0 everywhere: nothing drawn
  const overlay = new THREE.DataTexture(overlayData, t.width, t.height, THREE.RGBAFormat, THREE.UnsignedByteType);
  overlay.minFilter = overlay.magFilter = THREE.NearestFilter;
  overlay.colorSpace = THREE.SRGBColorSpace; // palette bytes are sRGB: decoded here, encoded again on output
  overlay.needsUpdate = true;
  const setOverlay = (rgba: Uint8Array | null): void => {
    if (rgba && rgba.length !== overlayData.length) throw new Error("setOverlay: the overlay does not match the terrain size");
    if (rgba) overlayData.set(rgba); else overlayData.fill(0);
    overlay.needsUpdate = true;
  };

  const material = new MeshToonNodeMaterial({ vertexColors: true, side: THREE.DoubleSide, gradientMap: bandGradient() });
  const height = textureLoad(heights, ivec2(attribute("texel", "vec2"))).r;
  material.positionNode = vec3(positionLocal.x, height, positionLocal.z);
  // Where the overlay has alpha the base colour goes to black and the overlay colour is emitted: it is not shaded.
  const ov = textureLoad(overlay, ivec2(attribute("texel", "vec2").add(0.5))) // fragment stage: the varying is interpolated, round it;
  material.colorNode = vec3(float(1).sub(ov.a));
  material.emissiveNode = ov.rgb.mul(ov.a);
  material.userData.lit = true;
  const mesh = new THREE.Mesh(geometry, material);
  mesh.raycast = () => {}; // the undisplaced grid is flat: picking uses the CPU mirror
  mesh.name = "terrain";
  return { mesh, grid: { nx, ny }, setHeights, setOverlay, dispose: () => { geometry.dispose(); material.dispose(); heights.dispose(); overlay.dispose(); } };
}
