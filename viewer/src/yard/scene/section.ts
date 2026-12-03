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
