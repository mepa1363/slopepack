// Stamp and brush params in the design document (spec 5.1). The same table and limits as
// src/slopepack/stamps.py; tests/fixtures/yard/ops/stamp_params.json keeps the two equal.
// Defaults are written into the item when the op is applied (source "default"), never filled in
// on read.
type Json = Record<string, any>; // the geometry is JSON data

export const TERRACE = "terrace";
export const PATH = "path";
export const BERM = "berm";
export const STEPS = "steps";
export const BRUSH = "concept_brush";
export const LINE_KINDS = [PATH, BERM, STEPS] as const; // a centreline; a wall stamp is not one of these
export const MAX_EDGES = 80;
export const MAX_STORED_EDGES = 499; // a patio drawn before M3-11a is kept as it is
export const MAX_STAMPS = 100;
export const DEFAULT_BATTER_RATIO = 3.0;
export const MAX_BATTER_RATIO = 100;
export const EDGE_LETTERS = "wb"; // w = retaining wall, b = batter
export const DEFAULT_EDGE = "w";
export const DEFAULT_PATH_WIDTH_M = 1;
export const DEFAULT_PATH_CROSS_PCT = 2;
export const MAX_PATH_WIDTH_M = 20;
export const MAX_SLOPE_PCT = 100;
export const DEFAULT_BERM_HEIGHT_M = 0.5;
export const DEFAULT_BERM_WIDTH_M = 2;
export const MAX_BERM_HEIGHT_M = 5;
export const MAX_BERM_WIDTH_M = 20;
export const DEFAULT_STEP_RISER_M = 0.17; // the placeholder rule's working value, not a confirmed riser
export const DEFAULT_STEP_TREAD_M = 0.3;
export const DEFAULT_STEP_WIDTH_M = 1; // as built; the spec table's 1.2 is not this default
export const DEFAULT_STEP_LANDING_N = 0; // as built: no landings
export const MAX_RISER_M = 1;
export const MAX_TREAD_M = 2;
export const MAX_STEP_WIDTH_M = 5;
export const MAX_LANDING_N = 100;
export const BRUSH_MODES = ["raise", "lower"] as const; // `smooth` is deferred
export const MAX_BRUSH_RADIUS_M = 20;
export const MAX_BRUSH_STRENGTH_M = 5;
export const MAX_BRUSH_POINTS = 500;
export const MAX_BRUSHES = 300;
export const MAX_BRUSH_POINTS_TOTAL = 50_000;
export const SIMPLIFY = "Simplify the outline: a terrace has at most 80 edges.";

export const STAMP_PARAMS: Record<string, Record<string, "number" | "text" | "bool">> = {
  [TERRACE]: { level_m: "number", edges: "text", batter_ratio: "number" },
  [PATH]: { width_m: "number", max_cross_slope_pct: "number", regrade: "bool" },
  [BERM]: { height_m: "number", width_m: "number" },
  [STEPS]: { max_riser_m: "number", tread_m: "number", width_m: "number", landing_every_n: "number" },
  [BRUSH]: { mode: "text", radius_m: "number", strength_m: "number" },
};

const isNumber = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);

const inRange = (value: unknown, limit: number): boolean => isNumber(value) && value > 0 && value <= limit;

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
  if (kind === PATH) {
    if (name === "regrade") return typeof value === "boolean" ? null : "`regrade` must be true or false.";
    const limit = name === "width_m" ? MAX_PATH_WIDTH_M : MAX_SLOPE_PCT;
    return inRange(value, limit) ? null : `\`${name}\` must be a number above 0 and at most ${limit}.`;
  }
  if (kind === BERM) {
    if (name === "height_m") {
      const ok = isNumber(value) && value !== 0 && Math.abs(value) <= MAX_BERM_HEIGHT_M;
      return ok ? null : "`height_m` must be a number other than 0, from -5 to 5.";
    }
    return inRange(value, MAX_BERM_WIDTH_M) ? null : "`width_m` must be a number above 0 and at most 20.";
  }
  if (kind === STEPS) {
    if (name === "landing_every_n") {
      const ok = isNumber(value) && value === Math.trunc(value) && value >= 0 && value <= MAX_LANDING_N;
      return ok ? null : "`landing_every_n` must be a whole number from 0 to 100.";
    }
    const limit = name === "max_riser_m" ? MAX_RISER_M : name === "tread_m" ? MAX_TREAD_M : MAX_STEP_WIDTH_M;
    return inRange(value, limit) ? null : `\`${name}\` must be a number above 0 and at most ${limit}.`;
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

/** Problems with a path, berm or steps centreline: a line of 2 to 500 points. */
export function lineProblems(geometry: Json): string[] {
  if (geometry.type !== "LineString") return ["A path, berm or steps stamp is a line."];
  const coords: unknown[] = geometry.coordinates;
  if (coords.length < 2 || coords.length > MAX_BRUSH_POINTS) return [`A line stamp has 2 to ${MAX_BRUSH_POINTS} points.`];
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
