// Grading stamps rasterised onto a height grid. Mirrors src/slopepack/grading.py (the authority).
// Preview only: the engine value replaces anything computed here.
import { cellCentre, distToSegment, pointInRing, sampleBilinear, type Grid, type HeightArray } from "./raster.ts";

export type Role = "designed" | "concept";
export const ROLE_INHERITED = 0;
export const ROLE_DESIGNED = 1;
export const ROLE_CONCEPT = 2;

export interface TerraceSpec {
  id: string;
  ring: [number, number][];
  level_m: number;
  role: Role;
  /** One letter per ring edge: "w" retaining wall, "b" batter. Undefined means all walls. */
  edges?: string;
  /** H:V; default 3. */
  batter_ratio?: number;
}

/** A path ribbon. Draped by default; with `regrade` each ribbon cell takes the ground height at its foot. */
export interface PathSpec {
  id: string;
  line: [number, number][];
  width_m: number;
  max_cross_slope_pct?: number; // the stamp's own target (default 2), not a City rule
  max_long_slope_pct?: number | null;
  regrade?: boolean;
  role: Role;
}

/** A berm (height_m > 0) or swale (< 0): cosine profile, height_m on the line, 0 at width_m/2. */
export interface BermSpec {
  id: string;
  line: [number, number][];
  height_m: number;
  width_m: number;
  role: Role;
}

export function cosineProfile(dist: number, halfWidth: number, height: number): number {
  return dist < halfWidth ? (height * (1 + Math.cos((Math.PI * dist) / halfWidth))) / 2 : 0;
}

export type StampSpec = TerraceSpec | PathSpec | BermSpec;
const isBerm = (s: StampSpec): s is BermSpec => "height_m" in s;
const isPath = (s: StampSpec): s is PathSpec => "line" in s && !("height_m" in s);

export interface Rasterized {
  design: Float64Array; // always float64: an absolute level (~1050 m) loses mm in float32
  role: Uint8Array; // 0 inherited, 1 designed, 2 concept
  owner: Int32Array; // index of the stamp whose pad or ribbon set the cell, or -1 (batter, berm: -1)
  /** false when the stamp's batter ran to the grid border without reaching the ground */
  daylit: boolean[];
}

function footOnLine(line: [number, number][], x: number, y: number): { fx: number; fy: number; d: number } {
  let best = Infinity;
  let fx = 0;
  let fy = 0;
  for (let k = 1; k < line.length; k++) {
    const [ax, ay] = line[k - 1];
    const [bx, by] = line[k];
    const dx = bx - ax;
    const dy = by - ay;
    const len2 = dx * dx + dy * dy;
    const t = len2 === 0 ? 0 : Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / len2));
    const px = ax + t * dx;
    const py = ay + t * dy;
    const d = Math.hypot(x - px, y - py);
    if (d < best) {
      best = d;
      fx = px;
      fy = py;
    }
  }
  return { fx, fy, d: best };
}

/** Row and column range [r0, r1] x [c0, c1] of the cells whose centres can lie in the box; null when none. */
function cellWindow(g: Grid, x0: number, x1: number, y0: number, y1: number): [number, number, number, number] | null {
  const c0 = Math.max(0, Math.floor((x0 - g.x0) / g.cell - 0.5) - 1), c1 = Math.min(g.nx - 1, Math.ceil((x1 - g.x0) / g.cell - 0.5) + 1);
  const r0 = Math.max(0, Math.floor((g.yTop - y1) / g.cell - 0.5) - 1), r1 = Math.min(g.ny - 1, Math.ceil((g.yTop - y0) / g.cell - 0.5) + 1);
  return c0 > c1 || r0 > r1 ? null : [r0, r1, c0, c1];
}

function bounds(points: readonly (readonly [number, number])[], grow: number): [number, number, number, number] {
  const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
  return [Math.min(...xs) - grow, Math.max(...xs) + grow, Math.min(...ys) - grow, Math.max(...ys) + grow];
}

const TILE = 16;

/**
 * Cell blocks a pad can change. The batter is a cone over the whole grid: a cell changes only if its distance
 * to an edge is below ratio x |level - ground|. The ring's bounding box contains every edge, so the distance
 * to the box is a lower bound. A tile (TILE x TILE cells) is kept when it overlaps the box, or when its distance
 * to the box is below ratio x the largest gap in the tile (+ one cell). Sound for any ground, so a ditch or a
 * bank far away still counts; only tiles that cannot change are skipped.
 */
function padTiles(existing: HeightArray, g: Grid, ring: readonly (readonly [number, number])[], level: number, ratio: number): [number, number, number, number][] {
  const [bx0, bx1, by0, by1] = bounds(ring, 0);
  const out: [number, number, number, number][] = [];
  for (let r0 = 0; r0 < g.ny; r0 += TILE)
    for (let c0 = 0; c0 < g.nx; c0 += TILE) {
      const r1 = Math.min(g.ny - 1, r0 + TILE - 1), c1 = Math.min(g.nx - 1, c0 + TILE - 1);
      // the tile's extent in metres, a cell wider than the centres so the edge cells are inside
      const tx0 = g.x0 + c0 * g.cell, tx1 = g.x0 + (c1 + 1) * g.cell, ty1 = g.yTop - r0 * g.cell, ty0 = g.yTop - (r1 + 1) * g.cell;
      const dx = Math.max(bx0 - tx1, tx0 - bx1, 0), dy = Math.max(by0 - ty1, ty0 - by1, 0);
      const dist = Math.hypot(dx, dy);
      let keep = dist === 0;
      if (!keep && ratio > 0) {
        let gap = 0;
        for (let r = r0; r <= r1 && !keep; r++)
          for (let c = c0; c <= c1; c++) {
            const d = Math.abs(level - existing[r * g.nx + c]!);
            if (d > gap) gap = d;
          }
        keep = dist < ratio * gap + g.cell;
      }
      if (keep) out.push([r0, r1, c0, c1]);
    }
  return out;
}

/**
 * Rasterise the stamps. With `windowed` (the default) each stamp visits only the cells it can change: a pad the
 * tiles its batter cone can reach (padTiles), a berm or path its bounding box grown by half the width. The result is identical to visiting every cell; `windowed: false` is the reference for the test.
 */
export function rasterizeStamps(existing: HeightArray, g: Grid, specs: StampSpec[], opts: { windowed?: boolean } = {}): Rasterized {
  const windowed = opts.windowed ?? true;
  const whole: [number, number, number, number] = [0, g.ny - 1, 0, g.nx - 1];
  for (const sp of specs) {
    if (isBerm(sp)) {
      if (sp.line.length < 2 || !(Number.isFinite(sp.width_m) && sp.width_m > 0))
        throw new Error(`berm ${sp.id} needs 2+ points and a width above 0`);
      if (!Number.isFinite(sp.height_m)) throw new Error(`berm ${sp.id} needs a finite height_m`);
      continue;
    }
    if (isPath(sp)) {
      if (sp.line.length < 2 || !(Number.isFinite(sp.width_m) && sp.width_m > 0))
        throw new Error(`path ${sp.id} needs 2+ points and a width above 0`);
      continue;
    }
    if (sp.ring.length < 3 || !Number.isFinite(sp.level_m))
      throw new Error(`stamp ${sp.id} needs a ring of 3+ points and a finite level_m`);
  }
  if (existing.length !== g.nx * g.ny) throw new Error("existing does not match the grid");
  const design = Float64Array.from(existing); // existing and level_m share one vertical reference
  const role = new Uint8Array(existing.length);
  const owner = new Int32Array(existing.length).fill(-1);
  const daylit: boolean[] = specs.map(() => true);
  // concept goes last (spec 5.2): it overwrites designed cells under it and relabels them
  // `concept`; within a role, document order, last wins.
  const order = specs
    .map((_, i) => i)
    .sort(
      (a, b) =>
        Number(specs[a].role === "concept") - Number(specs[b].role === "concept") ||
        Number(isBerm(specs[a])) - Number(isBerm(specs[b])) || // berms and swales add on top (spec 5.2)
        a - b,
    );
  for (const index of order) {
    const spec = specs[index];
    if (isBerm(spec)) {
      const half = spec.width_m / 2;
      const w = windowed ? cellWindow(g, ...bounds(spec.line, half)) : whole;
      if (!w) continue;
      for (let r = w[0]; r <= w[1]; r++)
        for (let c = w[2]; c <= w[3]; c++) {
          const [x, y] = cellCentre(g, r, c);
          const { d } = footOnLine(spec.line, x, y);
          const i = r * g.nx + c;
          if (d >= half || !Number.isFinite(design[i])) continue;
          design[i] += cosineProfile(d, half, spec.height_m);
          role[i] = spec.role === "concept" ? ROLE_CONCEPT : ROLE_DESIGNED;
        }
      continue;
    }
    if (isPath(spec)) {
      const ground = spec.regrade ? design.slice() : design; // read the design as it was before this ribbon
      const w = windowed ? cellWindow(g, ...bounds(spec.line, spec.width_m / 2)) : whole;
      if (spec.regrade && w)
        for (let r = w[0]; r <= w[1]; r++)
          for (let c = w[2]; c <= w[3]; c++) {
            const [x, y] = cellCentre(g, r, c);
            const { fx, fy, d } = footOnLine(spec.line, x, y);
            if (d > spec.width_m / 2) continue;
            const h = sampleBilinear(ground, g, fx, fy); // the design so far, earlier stamps included
            if (!Number.isFinite(h)) continue; // no ground data under the foot: stays inherited
            const i = r * g.nx + c;
            design[i] = h;
            role[i] = spec.role === "concept" ? ROLE_CONCEPT : ROLE_DESIGNED;
            owner[i] = index;
          }
      continue;
    }
    const n = spec.ring.length;
    const edges = spec.edges ?? "w".repeat(n);
    if (edges.length !== n || /[^wb]/.test(edges))
      throw new Error(`edges "${edges}" do not describe the ${n} edges of ${spec.id}`);
    const ratio = spec.batter_ratio ?? 3;
    const mark = spec.role === "concept" ? ROLE_CONCEPT : ROLE_DESIGNED;
    const hasBatter = edges.includes("b");
    if (hasBatter && !(Number.isFinite(ratio) && ratio > 0))
      throw new Error(`batter_ratio of ${spec.id} must be a finite number above 0`);
    const tiles = windowed ? padTiles(existing, g, spec.ring, spec.level_m, hasBatter ? ratio : 0) : [whole];
    for (const w of tiles)
    for (let r = w[0]; r <= w[1]; r++)
      for (let c = w[2]; c <= w[3]; c++) {
        const [x, y] = cellCentre(g, r, c);
        const i = r * g.nx + c;
        if (pointInRing(x, y, spec.ring)) {
          design[i] = spec.level_m;
          role[i] = mark;
          owner[i] = index;
          continue;
        }
        if (!hasBatter) continue;
        let nearest = Infinity;
        let batterD = Infinity;
        for (let k = 0; k < n; k++) {
          const a = spec.ring[k];
          const b = spec.ring[(k + 1) % n];
          const d = distToSegment(x, y, a[0], a[1], b[0], b[1]);
          if (d < nearest) nearest = d;
          if (edges[k] === "b" && d < batterD) batterD = d;
        }
        if (batterD > nearest + 1e-9) continue;
        const slope = batterD / ratio;
        const ex = existing[i];
        const shaped = ex <= spec.level_m ? Math.max(ex, spec.level_m - slope) : Math.min(ex, spec.level_m + slope);
        if (!Number.isFinite(ex) || shaped === ex) continue;
        if (r === 0 || r === g.ny - 1 || c === 0 || c === g.nx - 1) daylit[index] = false;
        // a batter never rewrites a cell that a pad (any stamp's) has already set
        if (owner[i] !== -1) continue;
        design[i] = shaped;
        role[i] = mark;
      }
  }
  return { design, role, owner, daylit };
}
