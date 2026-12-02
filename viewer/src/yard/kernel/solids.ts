// Wall and step solids as manifolds (manifold-3d, ADR 0029). The WASM is a lazy import: nothing
// here loads it until the first solid is requested (the first wall commit). Preview geometry
// from the scene is shown until the solid arrives.
type ManifoldModule = Awaited<ReturnType<typeof loadModule>>;

let loaded: Promise<ManifoldModule> | null = null;
let isLoaded = false;

async function loadModule() {
  const { default: Module } = await import("manifold-3d");
  const wasm = await Module();
  wasm.setup();
  isLoaded = true;
  return wasm;
}

function manifold(): Promise<ManifoldModule> {
  loaded ??= loadModule();
  return loaded;
}

/** True once the WASM has been fetched and instantiated. */
export function wasmLoaded(): boolean {
  return isLoaded;
}

export interface SolidInfo {
  volume: number; // m3
  isManifold: boolean;
  triangles: number;
}

function need(name: string, v: number): void {
  if (!(Number.isFinite(v) && v > 0)) throw new Error(`${name} must be a number above 0`);
}

/** A wall body: `length` along x, `thickness` along y, `height` along z, origin at the corner. */
export async function wallSolid(length: number, thickness: number, height: number): Promise<SolidInfo> {
  need("length", length);
  need("thickness", thickness);
  need("height", height);
  const { Manifold } = await manifold();
  const m = Manifold.cube([length, thickness, height], false);
  return describe(m);
}

export interface StepsInput {
  risers: number;
  riser_m: number;
  tread_m: number;
  width_m: number;
}

/** A stair body from the lower level: tread k (1 .. risers-1) is a block k risers high. */
export async function stepsSolid(s: StepsInput): Promise<SolidInfo> {
  need("riser_m", s.riser_m);
  need("tread_m", s.tread_m);
  need("width_m", s.width_m);
  if (!Number.isInteger(s.risers) || s.risers < 2) throw new Error("steps need at least 2 risers");
  const { Manifold } = await manifold();
  const blocks = [];
  for (let k = 1; k < s.risers; k++)
    blocks.push(Manifold.cube([s.tread_m, s.width_m, s.riser_m * k], false).translate([(k - 1) * s.tread_m, 0, 0]));
  return describe(Manifold.union(blocks));
}

function describe(m: { volume(): number; status(): unknown; isEmpty(): boolean; numTri(): number; delete(): void }): SolidInfo {
  // status() is "NoError" for a valid manifold (the library only builds manifolds)
  const info = { volume: m.volume(), isManifold: m.status() === "NoError" && !m.isEmpty(), triangles: m.numTri() };
  m.delete();
  return info;
}
