// Overlay maths on a height raster (spec §5.4): slope classes, cut/fill classes, contours and flow
// arrows. Pure functions, no DOM. The slope, interval and noise rules mirror src/slopepack/terrain.py
// (Horn gradient, CONTOUR_INTERVALS_M, ASPECT_K, slope_sigma_pct); the engine stays the authority and
// everything here is a preview. Row 0 is the north edge (see raster.ts).
import { cellCentre, type Grid, type HeightArray } from "./raster.ts";
import { ROLE_CONCEPT, ROLE_DESIGNED } from "./stamps.ts";

/** terrain.CONTOUR_INTERVALS_M */
export const CONTOUR_INTERVALS_M: readonly number[] = [0.1, 0.25, 0.5, 1.0];
/** terrain.ASPECT_K: a direction is shown only where slope exceeds this many noise sigmas. */
export const ASPECT_K = 2.45;

/** Smallest standard interval >= 2 x sigma, or null when sigma is too large for any (terrain.pick_interval). */
export function pickInterval(sigmaV: number): number | null {
  for (const interval of CONTOUR_INTERVALS_M) if (interval >= 2 * sigmaV - 1e-12) return interval;
  return null;
}

/** terrain.slope_sigma_pct: 1-sigma slope noise in percent from independent cell errors. */
export function slopeSigmaPct(sigmaV: number, cell: number): number {
  return ((100 * Math.sqrt(12)) / 8) * (sigmaV / cell);
}

/** Horn (1981) gradient (east, north) in m/m; NaN where any of the 3 x 3 window is missing or off the grid. */
export function hornGradientAt(z: HeightArray, g: Grid, r: number, c: number): [number, number] {
  if (r < 1 || c < 1 || r > g.ny - 2 || c > g.nx - 2) return [NaN, NaN];
  const at = (dr: number, dc: number): number => z[(r + dr) * g.nx + c + dc]!;
  const a = at(-1, -1), b = at(-1, 0), cc = at(-1, 1), d = at(0, -1), cen = at(0, 0), f = at(0, 1);
  const gg = at(1, -1), h = at(1, 0), i = at(1, 1);
  if (![a, b, cc, d, cen, f, gg, h, i].every(Number.isFinite)) return [NaN, NaN];
  return [((cc + 2 * f + i) - (a + 2 * d + gg)) / (8 * g.cell), ((a + 2 * b + cc) - (gg + 2 * h + i)) / (8 * g.cell)];
}

/** Slope in percent per cell (terrain.slope_pct of the Horn gradient); NaN at the border and next to no data. */
export function hornSlopePct(z: HeightArray, g: Grid): Float64Array {
  const out = new Float64Array(g.nx * g.ny).fill(NaN);
  for (let r = 1; r < g.ny - 1; r++)
    for (let c = 1; c < g.nx - 1; c++) {
      const [gx, gy] = hornGradientAt(z, g, r, c);
      out[r * g.nx + c] = 100 * Math.hypot(gx, gy);
    }
  return out;
}

/** Spec §5.4 classes. Each class is (lower, upper]; the first starts at 0. */
export const SLOPE_CLASS_UPPER_PCT: readonly number[] = [2, 5, 10, 20, 33, Infinity];
export const SLOPE_CLASS_LABELS: readonly string[] = ["0–2 %", "2–5 %", "5–10 %", "10–20 %", "20–33 %", "over 33 %"];

/** Class index 0..5, or -1 when the slope is unknown. A value within 1e-9 of an upper bound belongs below it. */
export function slopeClass(pct: number): number {
  if (!Number.isFinite(pct)) return -1;
  for (let k = 0; k < SLOPE_CLASS_UPPER_PCT.length; k++) if (pct <= SLOPE_CLASS_UPPER_PCT[k]! + 1e-9) return k;
  return SLOPE_CLASS_UPPER_PCT.length - 1;
}

export const CUTFILL_WHITE = 0; // within sigma, or not designed: no change can be told apart from noise
export const CUTFILL_CUT = 1; // ground is above the design
export const CUTFILL_FILL = 2; // design is above the ground
export const CUTFILL_NODATA = 3;
export const CUTFILL_INHERITED = 5; // not designed: no class
export const ROLE_CLASS_CONCEPT = 4; // concept ground: shown, never counted

/** Per-cell class of design minus existing ground. Only designed cells are coloured. */
export function cutFillClass(existing: HeightArray, design: HeightArray, role: Uint8Array, sigmaV: number): Uint8Array {
  if (!(Number.isFinite(sigmaV) && sigmaV >= 0)) throw new Error("cutFillClass needs a finite sigma >= 0");
  const out = new Uint8Array(role.length);
  for (let i = 0; i < role.length; i++) {
    if (role[i] === ROLE_CONCEPT) { out[i] = ROLE_CLASS_CONCEPT; continue; }
    if (role[i] !== ROLE_DESIGNED) { out[i] = CUTFILL_INHERITED; continue; }
    const dz = design[i]! - existing[i]!;
    if (!Number.isFinite(dz)) out[i] = CUTFILL_NODATA;
    else if (Math.abs(dz) <= sigmaV + 1e-12) out[i] = CUTFILL_WHITE;
    else out[i] = dz > 0 ? CUTFILL_FILL : CUTFILL_CUT;
  }
  return out;
}

export interface ContourSegment { level: number; x0: number; y0: number; x1: number; y1: number }

/** Marching squares over the lattice of cell centres. A value equal to the level counts as above it. */
export function contourSegments(z: HeightArray, g: Grid, interval: number, sigmaV: number): ContourSegment[] {
  if (!(interval > 0)) throw new Error("contour interval must be above 0");
  if (!(Number.isFinite(sigmaV) && sigmaV >= 0) || interval < 2 * sigmaV - 1e-12)
    throw new Error("contour interval must be at least 2 x sigma (use pickInterval, and draw none when it returns null)");
  let lo = Infinity, hi = -Infinity;
  for (let i = 0; i < z.length; i++) { const v = z[i]!; if (Number.isFinite(v)) { if (v < lo) lo = v; if (v > hi) hi = v; } }
  const out: ContourSegment[] = [];
  if (!Number.isFinite(lo)) return out;
  for (let k = Math.ceil(lo / interval); k <= Math.floor(hi / interval); k++) {
    const level = Math.round(k * interval * 1e9) / 1e9; // no float noise in the level
    for (let r = 0; r < g.ny - 1; r++)
      for (let c = 0; c < g.nx - 1; c++) {
        const tl = z[r * g.nx + c]!, tr = z[r * g.nx + c + 1]!, bl = z[(r + 1) * g.nx + c]!, br = z[(r + 1) * g.nx + c + 1]!;
        if (!(Number.isFinite(tl) && Number.isFinite(tr) && Number.isFinite(bl) && Number.isFinite(br))) continue;
        const code = (tl >= level ? 8 : 0) | (tr >= level ? 4 : 0) | (br >= level ? 2 : 0) | (bl >= level ? 1 : 0);
        if (code === 0 || code === 15) continue;
        const [x0, y0] = cellCentre(g, r, c);
        const [x1, y1] = cellCentre(g, r + 1, c + 1);
        const t = (a: number, b: number): number => (level - a) / (b - a);
        const edge = (e: "T" | "R" | "B" | "L"): [number, number] =>
          e === "T" ? [x0 + t(tl, tr) * g.cell, y0]
          : e === "B" ? [x0 + t(bl, br) * g.cell, y1]
          : e === "L" ? [x0, y0 - t(tl, bl) * g.cell]
          : [x1, y0 - t(tr, br) * g.cell];
        const push = (a: "T" | "R" | "B" | "L", b: "T" | "R" | "B" | "L"): void => {
          const [ax, ay] = edge(a), [bx, by] = edge(b);
          out.push({ level, x0: ax, y0: ay, x1: bx, y1: by });
        };
        switch (code) {
          case 1: case 14: push("L", "B"); break;
          case 2: case 13: push("B", "R"); break;
          case 3: case 12: push("L", "R"); break;
          case 4: case 11: push("T", "R"); break;
          case 6: case 9: push("T", "B"); break;
          case 7: case 8: push("T", "L"); break;
          default: { // 5 and 10: a saddle, decided by the mean of the four corners
            const high = (tl + tr + bl + br) / 4 >= level;
            if ((code === 5) === high) { push("T", "L"); push("B", "R"); } else { push("T", "R"); push("L", "B"); }
          }
        }
      }
  }
  return out;
}

export interface FlowArrow { x: number; y: number; dx: number; dy: number; slopePct: number }

/**
 * Downhill arrows on every `stride`-th interior cell, snapped to the 8 compass directions. An arrow is
 * drawn only where slope exceeds ASPECT_K x the slope noise (terrain.ASPECT_K); elsewhere the direction
 * is not known, so none is drawn. dx points east, dy north.
 */
export function flowArrows(z: HeightArray, g: Grid, stride: number, sigmaV: number): FlowArrow[] {
  if (!(Number.isInteger(stride) && stride >= 1)) throw new Error("stride must be a whole number >= 1");
  const min = ASPECT_K * slopeSigmaPct(sigmaV, g.cell);
  const out: FlowArrow[] = [];
  for (let r = stride; r < g.ny - 1; r += stride)
    for (let c = stride; c < g.nx - 1; c += stride) {
      const [gx, gy] = hornGradientAt(z, g, r, c);
      const slopePct = 100 * Math.hypot(gx, gy);
      if (!(slopePct >= min) || slopePct === 0) continue;
      const k = Math.round(Math.atan2(-gy, -gx) / (Math.PI / 4)); // downhill = -gradient, 45 degree steps
      const ang = (k * Math.PI) / 4;
      const snap = (v: number): number => (Math.abs(v) < 1e-12 ? 0 : v);
      const [x, y] = cellCentre(g, r, c);
      out.push({ x, y, dx: snap(Math.cos(ang)), dy: snap(Math.sin(ang)), slopePct });
    }
  return out;
}

// ---- Overlay texture (RGBA8, one texel per raster cell, alpha 0 = nothing drawn) ----

/** Slope heat-map colours for SLOPE_CLASS_LABELS (spec §5.4 has six classes; UI §2.2 has four, see the M3 report). */
export const SLOPE_PALETTE: readonly (readonly [number, number, number])[] = [
  [0xb9, 0xdb, 0x9a], [0xd3, 0xe4, 0x9a], [0xf1, 0xd9, 0x8a], [0xed, 0xa6, 0x5a], [0xd9, 0x70, 0x5a], [0xa8, 0x3d, 0x32],
];
export const CUT_RGB: readonly [number, number, number] = [0xb0, 0x7a, 0x4e]; // brown
export const FILL_RGB: readonly [number, number, number] = [0x6e, 0xa3, 0xcf]; // blue
export const CONCEPT_RGB: readonly [number, number, number] = [0xa8, 0xa8, 0xa0];
export const NODATA_RGB: readonly [number, number, number] = [0x58, 0x67, 0x70]; // --unknown
export const OVERLAY_ALPHA = 255; // opaque: the rendered pixels equal the palette

function put(out: Uint8Array, i: number, rgb: readonly [number, number, number], a = OVERLAY_ALPHA): void {
  out[i * 4] = rgb[0]; out[i * 4 + 1] = rgb[1]; out[i * 4 + 2] = rgb[2]; out[i * 4 + 3] = a;
}

/** Slope heat-map of a height raster. Cells with no slope (border, no data) stay transparent. */
export function slopeOverlay(z: HeightArray, g: Grid, status?: Uint8Array, deriveStatus?: Uint8Array): Uint8Array {
  const out = new Uint8Array(g.nx * g.ny * 4);
  // cells with status 0 (outside the data) are not valid, as terrain.horn_gradient's mask
  const masked = status ? Float64Array.from(z, (v, i) => (status[i]! > 0 ? v : NaN)) : z;
  const pct = hornSlopePct(masked, g);
  for (let i = 0; i < pct.length; i++) {
    const k = slopeClass(pct[i]!);
    if (k < 0) continue;
    const [r, gr, b] = SLOPE_PALETTE[k]!;
    // inferred (status 2, e.g. under a building): washed toward grey, as the base mesh does
    if (deriveStatus?.[i] === 2) { const m = (r + gr + b) / 3; put(out, i, [(r + m) / 2, (gr + m) / 2, (b + m) / 2 + 20].map(Math.round) as [number, number, number]); }
    else put(out, i, [r, gr, b]);
  }
  return out;
}

/** Cut/fill map. White (within sigma) is drawn as a white texel so "no change detectable" is shown, not left blank. */
export function cutFillOverlay(existing: HeightArray, design: HeightArray, role: Uint8Array, sigmaV: number, g: Grid): Uint8Array {
  const out = new Uint8Array(g.nx * g.ny * 4);
  const cls = cutFillClass(existing, design, role, sigmaV);
  for (let i = 0; i < cls.length; i++) {
    if (cls[i] === CUTFILL_INHERITED) continue; // not designed: nothing to show
    if (cls[i] === CUTFILL_NODATA) put(out, i, NODATA_RGB); // a designed cell the ground data cannot judge stays visible
    else if (cls[i] === CUTFILL_WHITE) put(out, i, [255, 255, 255]);
    else if (cls[i] === CUTFILL_CUT) put(out, i, CUT_RGB);
    else if (cls[i] === CUTFILL_FILL) put(out, i, FILL_RGB);
    else if (cls[i] === ROLE_CLASS_CONCEPT) put(out, i, CONCEPT_RGB, 120);
  }
  return out;
}
