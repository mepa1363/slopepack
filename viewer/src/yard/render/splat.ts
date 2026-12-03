// Ground paint on the GPU terrain (spec §8.3, M5-03): a TSL colour node that blends the painted class
// colour over the slope colour from a small class texture, with soft detail noise. Cells over 20 %
// slope sample the detail in three planes so it does not stretch down the slope. Colour only: paint
// never moves a height. Loads three/webgpu, so import it dynamically, only when the draft has paint.
import * as THREE from "three";
import { MeshLambertNodeMaterial } from "three/webgpu";
import { attribute, float, ivec2, mix, normalWorld, positionLocal, positionWorld, select, textureLoad, vec3, vec4, mx_noise_float, vertexColor } from "three/tsl";
import type { GpuTerrain } from "./terrain.ts";
import type { PaintWindow } from "./paint-texture.ts";
import { TRIPLANAR_ABOVE_PCT } from "./paint-texture.ts";
import { CELL_M, CLASSES } from "../doc/paint.ts";
import { getSpec } from "./materials/registry.ts";

/** final: lit colour. id: flat class colours (0/1 per channel) for tests. triplanar: white where triplanar sampling is used. */
export type SplatView = "final" | "id" | "triplanar";

/** Flat colours of the `id` view, by class index; unpainted is black. Channels are 0 or 1, so no colour conversion moves them. */
export const ID_COLOURS: Record<(typeof CLASSES)[number], [number, number, number]> = {
  lawn: [1, 0, 0], mulch: [0, 1, 0], gravel: [0, 0, 1], pavers: [1, 1, 0], flagstone: [0, 1, 1], soil: [1, 0, 1],
};

export interface Splat {
  setView(view: SplatView): void;
  dispose(): void;
}

export function applySplat(terrain: GpuTerrain, win: PaintWindow | null, view: SplatView = "final"): Splat {
  const material = terrain.mesh.material as MeshLambertNodeMaterial;
  const before = { vertexColors: material.vertexColors, colorNode: material.colorNode, outputNode: material.outputNode };
  const classes = new THREE.DataTexture(win ? win.data : new Uint8Array([0]), win ? win.w : 1, win ? win.h : 1, THREE.RedFormat, THREE.UnsignedByteType);
  classes.minFilter = classes.magFilter = THREE.NearestFilter;
  classes.needsUpdate = true;
  const palette = new Float32Array(8 * 4);
  const ids = new Float32Array(8 * 4);
  CLASSES.forEach((c, k) => {
    const col = new THREE.Color(getSpec(c, "stylized").base); // working (linear) space
    palette.set([col.r, col.g, col.b, 1], (k + 1) * 4);
    ids.set([...ID_COLOURS[c], 1], (k + 1) * 4);
  });
  const mkTable = (data: Float32Array): THREE.DataTexture => {
    const t = new THREE.DataTexture(data, 8, 1, THREE.RGBAFormat, THREE.FloatType);
    t.minFilter = t.magFilter = THREE.NearestFilter;
    t.needsUpdate = true;
    return t;
  };
  const paletteTex = mkTable(palette), idTex = mkTable(ids);

  // Pack-local east/north of this fragment (mesh z is minus north). Local, not world: the window is in pack metres.
  const east = positionLocal.x, north = positionLocal.z.negate();
  const w = win?.w ?? 1, h = win?.h ?? 1;
  const u = east.sub(win?.localX0 ?? 0).div(CELL_M).floor();
  const v = north.sub(win?.localY0 ?? 0).div(CELL_M).floor();
  const inside = win ? u.greaterThanEqual(0).and(v.greaterThanEqual(0)).and(u.lessThan(w)).and(v.lessThan(h)) : float(0).greaterThan(1);
  const cls = select(inside, textureLoad(classes, ivec2(u.max(0).min(w - 1).toInt(), v.max(0).min(h - 1).toInt())).r.mul(255).round(), float(0));
  const painted = cls.greaterThan(0.5);

  // Detail: planar on gentle ground, three planes above TRIPLANAR_ABOVE_PCT.
  const slope = attribute("slope", "float");
  const steep = slope.greaterThan(TRIPLANAR_ABOVE_PCT);
  const f = 3.0;
  const planar = mx_noise_float(vec3(east.mul(f), north.mul(f), 0.5));
  const n = normalWorld.abs();
  const wsum = n.x.add(n.y).add(n.z).max(1e-6);
  const px = mx_noise_float(vec3(positionWorld.y.mul(f), positionWorld.z.mul(f), 0.5));
  const py = planar;
  const pz = mx_noise_float(vec3(positionWorld.x.mul(f), positionWorld.y.mul(f), 0.5));
  const tri = px.mul(n.x).add(py.mul(n.y)).add(pz.mul(n.z)).div(wsum);
  const detail = select(steep, tri, planar);

  const entry = (tex: THREE.DataTexture) => textureLoad(tex, ivec2(cls.toInt(), 0)).rgb;
  const finalColour = mix(vertexColor(), entry(paletteTex).mul(detail.mul(0.12).add(0.94)), select(painted, float(1), float(0)));

  const apply = (which: SplatView): void => {
    // With a colour node the material would multiply by the vertex colour again, so the node carries it.
    material.vertexColors = which === "final" ? false : before.vertexColors;
    material.colorNode = which === "final" ? finalColour : before.colorNode;
    material.outputNode = which === "id" ? vec4(entry(idTex), 1) : which === "triplanar" ? vec4(select(steep, vec3(1, 1, 1), vec3(0, 0, 0)), 1) : before.outputNode;
    material.needsUpdate = true;
  };
  apply(view);
  return {
    setView: apply,
    dispose() {
      Object.assign(material, before);
      material.needsUpdate = true;
      classes.dispose(); paletteTex.dispose(); idTex.dispose();
    },
  };
}
