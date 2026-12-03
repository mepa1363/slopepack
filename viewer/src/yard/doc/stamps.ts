// Stamp and brush params in the design document (spec 5.1). The same table and limits as
// src/slopepack/stamps.py; tests/fixtures/yard/ops/stamp_params.json keeps the two equal.
// Defaults are written into the item when the op is applied (source "default"), never filled in
// on read.
type Json = Record<string, any>; // the geometry is JSON data

export const TERRACE = "terrace";
export const BRUSH = "concept_brush";
export const MAX_EDGES = 80;
export const MAX_STORED_EDGES = 499; // a patio drawn before M3-11a is kept as it is
export const MAX_STAMPS = 100;
export const DEFAULT_BATTER_RATIO = 3.0;
export const MAX_BATTER_RATIO = 100;
export const EDGE_LETTERS = "wb"; // w = retaining wall, b = batter
export const DEFAULT_EDGE = "w";
export const BRUSH_MODES = ["raise", "lower"] as const; // `smooth` is deferred
export const MAX_BRUSH_RADIUS_M = 20;
export const MAX_BRUSH_STRENGTH_M = 5;
export const MAX_BRUSH_POINTS = 500;
export const MAX_BRUSHES = 300;
export const MAX_BRUSH_POINTS_TOTAL = 50_000;
export const SIMPLIFY = "Simplify the outline: a terrace has at most 80 edges.";

export const STAMP_PARAMS: Record<string, Record<string, "number" | "text">> = {
  [TERRACE]: { level_m: "number", edges: "text", batter_ratio: "number" },
  [BRUSH]: { mode: "text", radius_m: "number", strength_m: "number" },
};

const isNumber = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);

/** Why `value` is not allowed for param `name` of `kind`, or null. Range and type only. */
export function valueProblem(kind: string, name: string, value: unknown, strict = true): string | null {
  if (kind === TERRACE) {
    if (name === "level_m") return isNumber(value) && value > -1000 && value < 10_000 ? null : "`level_m` must be a number from -1000 to 10000.";
    if (name === "edges") {
      const ok = typeof value === "string" && value.length >= 1 && value.length <= (strict ? MAX_EDGES : MAX_STORED_EDGES) && [...value].every((c) => EDGE_LETTERS.includes(c));
      return ok ? null : "`edges` is one letter per edge: w (wall) or b (batter).";
    }
    return isNumber(value) && value > 0 && value <= MAX_BATTER_RATIO ? null : "`batter_ratio` must be a number above 0 and at most 100.";
  }
  if (name === "mode") return typeof value === "string" && (BRUSH_MODES as readonly string[]).includes(value) ? null : "`mode` must be raise or lower.";
  const limit = name === "radius_m" ? MAX_BRUSH_RADIUS_M : MAX_BRUSH_STRENGTH_M;
  return isNumber(value) && value > 0 && value <= limit ? null : `\`${name}\` must be a number above 0 and at most ${limit}.`;
}

export const edgeCount = (ring: unknown[]): number => ring.length - 1;

/** Problems with a terrace outline alone: one closed ring of at most 80 edges. */
export function outlineProblems(geometry: Json, strict = true): string[] {
  const rings: number[][][] = geometry.coordinates;
  if (rings.length !== 1) return ["A terrace outline is one ring without holes."];
  const ring = rings[0];
  const [a, b] = [ring[0], ring[ring.length - 1]];
  if (ring.length < 4 || a[0] !== b[0] || a[1] !== b[1]) return ["A terrace outline must be a closed ring."];
  if (edgeCount(ring) > (strict ? MAX_EDGES : MAX_STORED_EDGES)) return [SIMPLIFY];
  return [];
}

/** Problems with a terrace stamp: the outline, then one `edges` letter for each edge. */
export function terraceProblems(params: Json, geometry: Json, strict = true): string[] {
  const outline = outlineProblems(geometry, strict);
  if (outline.length) return outline;
  const edges = params.edges?.value;
  if (typeof edges === "string" && edges.length !== edgeCount(geometry.coordinates[0])) return ["`edges` needs one letter for each edge of the outline."];
  return [];
}

/** The params a new terrace gets when the op leaves them out, labelled `default`. */
export function defaultTerraceParams(ringEdges: number): Json {
  return {
    edges: { value: DEFAULT_EDGE.repeat(ringEdges), source: "default" },
    batter_ratio: { value: DEFAULT_BATTER_RATIO, source: "default" },
  };
}
