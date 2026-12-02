// Plant placement as design ops (M4-08, spec 6.3). Pure: every function returns an op (an `add` of
// target "plant", or a batch of them) and never touches a document. Ids come from `mint` so the
// result is deterministic under test. A plant stays a plant: no params, species is the op kind.
import type { Doc, DesignOp } from "./document.ts";
import { speciesById } from "../catalog/species.ts";

type Slot = "A" | "B" | "C";
type XY = [number, number];
export interface Meta {
  origin: string;
  at: string;
}
/** The batch op holds at most this many ops (schema/design_ops.schema.json). */
export const MAX_PLANTS_PER_ACTION = 200;
const EPS = 1e-9;
const EDGE_TOL_M = 1e-7; // a distance: a point this close to an edge counts as on it
const fmt = (v: number): number => Number(v.toPrecision(4));
const round6 = (v: number): number => Math.round(v * 1e6) / 1e6;

const known = (species: string): void => {
  if (!speciesById(species)) throw new Error(`\`${species}\` is not in the species catalogue.`);
};

function addOp(species: string, option: Slot, at: XY, mint: () => string, meta: Meta, note: string, bed_id?: string) {
  return {
    op: "add", op_id: mint(), origin: meta.origin, at: meta.at, note, target: "plant", id: mint(), kind: species, option,
    geometry_projected: { type: "Point", coordinates: [round6(at[0]), round6(at[1])] },
    ...(bed_id ? { bed_id } : {}), values: {},
  };
}

function finish(adds: ReturnType<typeof addOp>[], mint: () => string, meta: Meta, note: string): DesignOp {
  if (adds.length === 0) throw new Error("Nothing to plant: the area or line is too small for that spacing.");
  if (adds.length > MAX_PLANTS_PER_ACTION) {
    throw new Error(`That is ${adds.length} plants. At most ${MAX_PLANTS_PER_ACTION} can be placed in one action: use a larger spacing or a smaller area.`);
  }
  if (adds.length === 1) return adds[0] as unknown as DesignOp;
  return { op: "batch", op_id: mint(), origin: meta.origin, at: meta.at, note, ops: adds } as unknown as DesignOp;
}

export function singlePlantOp(p: { species: string; option: Slot; at: XY }, mint: () => string, meta: Meta): DesignOp {
  known(p.species);
  if (!p.at.every(Number.isFinite)) throw new Error("A plant needs real coordinates.");
  return addOp(p.species, p.option, p.at, mint, meta, "single plant") as unknown as DesignOp;
}

/** Plants along a line, `spacing_m` apart by arc length, the first at the start: floor(L / s) + 1 plants. */
export function hedgeOp(p: { species: string; option: Slot; line: XY[]; spacing_m: number; bed_id?: string }, mint: () => string, meta: Meta): DesignOp {
  known(p.species);
  if (!(p.spacing_m > 0) || !Number.isFinite(p.spacing_m)) throw new Error("The spacing must be a number above 0 m.");
  if (p.line.length < 2 || !p.line.every((q) => Number.isFinite(q[0]) && Number.isFinite(q[1]))) {
    throw new Error("A hedge needs a line of at least two points with real coordinates.");
  }
  const seg = p.line.slice(1).map((b, i) => Math.hypot(b[0] - p.line[i][0], b[1] - p.line[i][1]));
  const total = seg.reduce((a, b) => a + b, 0);
  if (!(total > EPS)) throw new Error("The hedge line has no length.");
  const count = Math.floor(total / p.spacing_m + EPS) + 1;
  if (count > MAX_PLANTS_PER_ACTION) throw new Error(`That is ${count} plants. At most ${MAX_PLANTS_PER_ACTION} can be placed in one action.`);
  const note = `hedge, ${fmt(p.spacing_m)} m spacing`;
  const adds = [];
  for (let k = 0; k < count; k++) {
    let d = Math.min(k * p.spacing_m, total);
    let i = 0;
    while (i < seg.length - 1 && d > seg[i] + EPS) d -= seg[i++];
    const t = seg[i] > 0 ? Math.min(d / seg[i], 1) : 0;
    const [a, b] = [p.line[i], p.line[i + 1]];
    adds.push(addOp(p.species, p.option, [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t], mint, meta, note, p.bed_id));
  }
  return finish(adds, mint, meta, note);
}

function inside(rings: XY[][], x: number, y: number): boolean {
  let hit = false;
  for (const ring of rings) {
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i];
      const [xj, yj] = ring[j];
      const len = Math.hypot(xj - xi, yj - yi);
      if (len > 0) {
        // on an edge counts as outside (a plant is placed strictly inside); the tolerance is a distance
        const onLine = Math.abs((x - xi) * (yj - yi) - (y - yi) * (xj - xi)) <= EDGE_TOL_M * len;
        if (onLine && x >= Math.min(xi, xj) - EDGE_TOL_M && x <= Math.max(xi, xj) + EDGE_TOL_M && y >= Math.min(yi, yj) - EDGE_TOL_M && y <= Math.max(yi, yj) + EDGE_TOL_M) return false;
      }
      if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
    }
  }
  return hit;
}

/** Plants on a square grid of spacing 1 / sqrt(density), cell-centred from the bounding box minimum, strictly inside `ring` (minus `holes`). Works in coordinates relative to the box corner so UTM-sized numbers do not blur the edge test. */
export function massOp(p: { species: string; option: Slot; ring: XY[]; holes?: XY[][]; density_per_m2: number; bed_id?: string }, mint: () => string, meta: Meta): DesignOp {
  known(p.species);
  if (!(p.density_per_m2 > 0) || !Number.isFinite(p.density_per_m2)) throw new Error("The density must be a number above 0 plants per m2.");
  const all = [p.ring, ...(p.holes ?? [])];
  if (p.ring.length < 4 || !all.every((r) => r.every((q) => Number.isFinite(q[0]) && Number.isFinite(q[1])))) {
    throw new Error("The area needs an outline of at least three corners with real coordinates.");
  }
  const step = 1 / Math.sqrt(p.density_per_m2);
  const x0 = Math.min(...p.ring.map((q) => q[0]));
  const y0 = Math.min(...p.ring.map((q) => q[1]));
  const local = all.map((r) => r.map((q): XY => [q[0] - x0, q[1] - y0]));
  const w = Math.max(...local[0].map((q) => q[0]));
  const h = Math.max(...local[0].map((q) => q[1]));
  const nx = Math.ceil(w / step - EPS);
  const ny = Math.ceil(h / step - EPS);
  if (nx * ny > 100 * MAX_PLANTS_PER_ACTION) throw new Error(`That density is too fine for this area: at most ${MAX_PLANTS_PER_ACTION} plants can be placed in one action. Use a lower density or a smaller area.`);
  const note = `mass planting, ${fmt(p.density_per_m2)} plants/m2`;
  const adds = [];
  for (let i = 0; i < nx; i++) {
    for (let j = 0; j < ny; j++) {
      const x = (i + 0.5) * step;
      const y = (j + 0.5) * step;
      if (!inside(local, x, y)) continue;
      adds.push(addOp(p.species, p.option, [x0 + x, y0 + y], mint, meta, note, p.bed_id));
      if (adds.length > MAX_PLANTS_PER_ACTION) throw new Error(`That is more than ${MAX_PLANTS_PER_ACTION} plants. At most ${MAX_PLANTS_PER_ACTION} can be placed in one action: use a lower density or a smaller area.`);
    }
  }
  return finish(adds, mint, meta, note);
}

/** Mass planting into a planting bed (an object of kind `planting`): sets `bed_id` and the bed's option. */
export function bedMassOp(doc: Doc, p: { bed_id: string; species: string; density_per_m2: number }, mint: () => string, meta: Meta): DesignOp {
  const bed = doc.objects.find((o) => o.id === p.bed_id && o.kind === "planting");
  if (!bed) throw new Error("That is not a planting bed in this design.");
  const [outline, ...holes] = (bed.geometry_projected as { coordinates: XY[][] }).coordinates;
  return massOp({ species: p.species, option: bed.option as Slot, ring: outline, holes, density_per_m2: p.density_per_m2, bed_id: bed.id }, mint, meta);
}
