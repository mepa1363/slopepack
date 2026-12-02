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
  return addOp(p.species, p.option, p.at, mint, meta, "single plant") as unknown as DesignOp;
}

/** Plants along a line, `spacing_m` apart by arc length, the first at the start: floor(L / s) + 1 plants. */
export function hedgeOp(p: { species: string; option: Slot; line: XY[]; spacing_m: number; bed_id?: string }, mint: () => string, meta: Meta): DesignOp {
  known(p.species);
  if (!(p.spacing_m > 0) || !Number.isFinite(p.spacing_m)) throw new Error("The spacing must be a number above 0 m.");
  const seg = p.line.slice(1).map((b, i) => Math.hypot(b[0] - p.line[i][0], b[1] - p.line[i][1]));
  const total = seg.reduce((a, b) => a + b, 0);
  const count = Math.floor(total / p.spacing_m + EPS) + 1;
  if (count > MAX_PLANTS_PER_ACTION) throw new Error(`That is ${count} plants. At most ${MAX_PLANTS_PER_ACTION} can be placed in one action.`);
  const note = `hedge, ${p.spacing_m} m spacing`;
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
      // on an edge counts as outside: a plant is placed strictly inside
      const cross = (x - xi) * (yj - yi) - (y - yi) * (xj - xi);
      if (Math.abs(cross) < EPS && x >= Math.min(xi, xj) - EPS && x <= Math.max(xi, xj) + EPS && y >= Math.min(yi, yj) - EPS && y <= Math.max(yi, yj) + EPS) return false;
      if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
    }
  }
  return hit;
}

/** Plants on a square grid of spacing 1 / sqrt(density), cell-centred from the bounding box minimum, strictly inside `rings` (the first is the outline). */
export function massOp(p: { species: string; option: Slot; ring: XY[]; holes?: XY[][]; density_per_m2: number; bed_id?: string }, mint: () => string, meta: Meta): DesignOp {
  known(p.species);
  if (!(p.density_per_m2 > 0) || !Number.isFinite(p.density_per_m2)) throw new Error("The density must be a number above 0 plants per m2.");
  const step = 1 / Math.sqrt(p.density_per_m2);
  const xs = p.ring.map((q) => q[0]);
  const ys = p.ring.map((q) => q[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const cells = Math.ceil((x1 - x0) / step) * Math.ceil((y1 - y0) / step);
  if (cells > 100 * MAX_PLANTS_PER_ACTION) throw new Error(`That density would try ${cells} grid points: at most ${MAX_PLANTS_PER_ACTION} plants can be placed in one action.`);
  const note = `mass planting, ${p.density_per_m2} plants/m2`;
  const rings = [p.ring, ...(p.holes ?? [])];
  const adds = [];
  for (let x = x0 + step / 2; x < x1; x += step) {
    for (let y = y0 + step / 2; y < y1; y += step) {
      if (inside(rings, x, y)) adds.push(addOp(p.species, p.option, [x, y], mint, meta, note, p.bed_id));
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
