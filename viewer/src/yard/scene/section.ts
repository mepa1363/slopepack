// The cut-open diorama section (UI guide §3, M2-11): the ground profile against a pad level,
// split into dig (ground above the pad) and fill (ground below it). Pure geometry in (s, z)
// metres, s along the cut, so areas are exact and testable; the mesh and hatch come on top.

export type P2 = [number, number];

/** Regions between the profile and the pad level. Each polygon is closed implicitly. */
export function cutSection(profile: P2[], padZ: number): { dig: P2[][]; fill: P2[][] } {
  if (profile.length < 2) throw new Error("a section needs at least two ground samples");
  for (let i = 0; i < profile.length; i++) {
    if (!Number.isFinite(profile[i][0]) || !Number.isFinite(profile[i][1])) {
      throw new Error("a ground sample has no height: split the profile at the gap (unknown, never guessed)");
    }
    if (i > 0 && !(profile[i][0] > profile[i - 1][0])) throw new Error("samples must be sorted by distance along the cut");
  }
  const dig: P2[][] = [], fill: P2[][] = [];
  let current: P2[] = [], side = 0; // +1 ground above pad (dig), -1 below (fill)
  const flush = () => {
    if (current.length >= 3) (side > 0 ? dig : fill).push(current);
    current = [];
  };
  for (let i = 0; i < profile.length; i++) {
    const [s, z] = profile[i];
    const d = z - padZ;
    if (i > 0) {
      const [s0, z0] = profile[i - 1];
      const d0 = z0 - padZ;
      if ((d0 < 0 && d > 0) || (d0 > 0 && d < 0)) { // the profile crosses the pad level
        const sc = s0 + (s - s0) * (d0 / (d0 - d));
        if (current.length) { current.push([sc, padZ]); flush(); }
        current = [[sc, padZ]];
        side = d > 0 ? 1 : -1;
      }
    }
    if (d === 0) { if (current.length) { current.push([s, padZ]); flush(); } current = [[s, padZ]]; side = 0; continue; }
    const sign = d > 0 ? 1 : -1;
    if (current.length === 0) current = [[s, padZ]];
    // else: the previous point sat on the pad (side 0) or we continue the same region
    side = sign;
    current.push([s, z]);
  }
  if (current.length) { current.push([current[current.length - 1][0], padZ]); flush(); }
  return { dig, fill };
}

export function polygonArea(poly: P2[]): number {
  let a = 0;
  for (let i = 0; i < poly.length; i++) {
    const [x0, y0] = poly[i], [x1, y1] = poly[(i + 1) % poly.length];
    a += x0 * y1 - x1 * y0;
  }
  return Math.abs(a) / 2;
}

/** Deterministic small offsets for the hand-inked line: mulberry32 from a seed, in [-amplitude, amplitude]. */
export function wobbleOffsets(seed: number, count: number, amplitude: number): number[] {
  let t = seed >>> 0;
  const next = (): number => {
    t = (t + 0x6d2b79f5) >>> 0;
    let r = Math.imul(t ^ (t >>> 15), 1 | t);
    r = (r + Math.imul(r ^ (r >>> 7), 61 | r)) ^ r;
    return ((r ^ (r >>> 14)) >>> 0) / 4294967296;
  };
  return Array.from({ length: count }, () => (next() * 2 - 1) * amplitude);
}

export const EXAGGERATIONS = [1, 1.5, 2] as const;

/** Render-only height exaggeration about `base`. Never applied to numbers, raycasts or checks. */
export function exaggerate(h: number, factor: number, base: number): number {
  if (!(EXAGGERATIONS as readonly number[]).includes(factor)) throw new Error("exaggeration must be 1, 1.5 or 2");
  return base + (h - base) * factor;
}

// --- The two cut faces of the diorama (M2-11c) ---------------------------------------------------
// A section runs along a straight edge of the heightfield. All of it is plain data in (s, z): s metres
// along the edge, z metres above the pack origin. Heights are true heights; the exaggeration is a
// scale of the drawn world and never enters here.

export const TOPSOIL_M = 0.45; // UI guide §3.3
export const SLAB_M = 2.2;
/** Heights this close are the same ground: float32 design rasters against float64 DEMs would otherwise make slivers. */
export const SAME_GROUND_M = 0.001;
const NO_HEIGHT = "a ground sample has no height: split the profile at the gap (unknown, never guessed)";

export type EdgeName = "N" | "E" | "S" | "W";
export interface Edge { a: [number, number]; b: [number, number] }

/** The two edges on the camera's side of the target; `bearingDeg` is the camera's bearing from the target (north 0, east 90). */
export function facingEdges(bearingDeg: number): [EdgeName, EdgeName] {
  const r = (bearingDeg * Math.PI) / 180;
  const east = Math.sin(r), north = Math.cos(r);
  return [north >= 0 ? "N" : "S", east >= 0 ? "E" : "W"];
}

export interface SectionProfile {
  edge: Edge;
  s: number[];
  existing: number[];
  design: number[];
  /** Underside of the topsoil band: design minus TOPSOIL_M at each sample. */
  topsoilBase: number[];
  /** The slab's flat bottom: SLAB_M below the lowest ground on this section. */
  bottom: number;
}

/** Sample both ground surfaces along an edge, about every `step` metres (the end samples are exact). */
export function sectionProfile(
  edge: Edge, step: number,
  existingAt: (x: number, y: number) => number, designAt: (x: number, y: number) => number,
  /** The slab's flat bottom. Pass one value for both faces so they join in one solid slab; default: this section's own. */
  bottom?: number,
): SectionProfile {
  const length = Math.hypot(edge.b[0] - edge.a[0], edge.b[1] - edge.a[1]);
  if (!(length > 0) || !(step > 0)) throw new Error("a section needs an edge with length and a positive step");
  const n = Math.max(1, Math.round(length / step));
  const s: number[] = [], existing: number[] = [], design: number[] = [];
  for (let i = 0; i <= n; i++) {
    const t = i / n;
    const x = edge.a[0] + (edge.b[0] - edge.a[0]) * t, y = edge.a[1] + (edge.b[1] - edge.a[1]) * t;
    s.push(length * t); existing.push(existingAt(x, y)); design.push(designAt(x, y));
  }
  if (![...existing, ...design].every(Number.isFinite)) throw new Error(NO_HEIGHT);
  return { edge, s, existing, design, topsoilBase: design.map(z => z - TOPSOIL_M), bottom: bottom ?? Math.min(...existing, ...design) - SLAB_M };
}

/** Dig (existing above design) and fill (design above existing) regions between two profiles. */
export function cutBetween(s: number[], existing: number[], design: number[]): { dig: P2[][]; fill: P2[][] } {
  if (s.length < 2 || existing.length !== s.length || design.length !== s.length) throw new Error("a section needs matching profiles of at least two samples");
  for (let i = 0; i < s.length; i++) {
    if (!Number.isFinite(existing[i]!) || !Number.isFinite(design[i]!)) throw new Error(NO_HEIGHT);
    if (i > 0 && !(s[i]! > s[i - 1]!)) throw new Error("samples must be sorted by distance along the cut");
  }
  const dig: P2[][] = [], fill: P2[][] = [];
  let cur: { side: number; up: P2[]; lo: P2[] } | null = null;
  const close = (): void => {
    if (!cur) return;
    const poly = [...cur.up, ...[...cur.lo].reverse()];
    if (poly.length >= 3 && polygonArea(poly) > 0) (cur.side > 0 ? dig : fill).push(poly);
    cur = null;
  };
  const open = (side: number): void => { cur = { side, up: [], lo: [] }; };
  const add = (x: number, e: number, d: number): void => {
    cur!.up.push([x, Math.max(e, d)]); cur!.lo.push([x, Math.min(e, d)]);
  };
  const sign = (i: number): number => { const v = existing[i]! - design[i]!; return v > SAME_GROUND_M ? 1 : v < -SAME_GROUND_M ? -1 : 0; };
  for (let i = 0; i < s.length; i++) {
    const sg = sign(i), prev = i > 0 ? sign(i - 1) : 0;
    if (i > 0 && prev * sg < 0) { // the profiles cross between the samples
      const d0 = existing[i - 1]! - design[i - 1]!, d1 = existing[i]! - design[i]!;
      const t = d0 / (d0 - d1);
      const xc = s[i - 1]! + (s[i]! - s[i - 1]!) * t, zc = existing[i - 1]! + (existing[i]! - existing[i - 1]!) * t;
      add(xc, zc, zc); close(); open(sg); add(xc, zc, zc);
    }
    if (sg === 0) { if (cur) { add(s[i]!, existing[i]!, design[i]!); close(); } continue; }
    if (!cur) { open(sg); if (i > 0 && prev === 0) add(s[i - 1]!, existing[i - 1]!, design[i - 1]!); }
    add(s[i]!, existing[i]!, design[i]!);
  }
  close();
  return { dig, fill };
}

/** A point on the section as three.js axes: x east, y up, z = -north (the pack's scene convention). */
export function toWorldXYZ(edge: Edge, s: number, z: number): [number, number, number] {
  const length = Math.hypot(edge.b[0] - edge.a[0], edge.b[1] - edge.a[1]);
  const t = s / length;
  return [edge.a[0] + (edge.b[0] - edge.a[0]) * t, z, -(edge.a[1] + (edge.b[1] - edge.a[1]) * t)];
}
