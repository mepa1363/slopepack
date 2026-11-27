import type { Pack, PackTerrace, Point } from "./pack";
import { elevationAt } from "./probe";

/** Even-odd ray test of one ring. */
function onSegment(a: Point, b: Point, x: number, y: number): boolean {
  const cross = (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]);
  const eps = 1e-9 * Math.max(1, Math.hypot(b[0] - a[0], b[1] - a[1]));
  return (
    Math.abs(cross) <= eps &&
    x >= Math.min(a[0], b[0]) - 1e-9 && x <= Math.max(a[0], b[0]) + 1e-9 &&
    y >= Math.min(a[1], b[1]) - 1e-9 && y <= Math.max(a[1], b[1]) + 1e-9
  );
}

/** Inside or on the edge of a ring, as shapely's `covers` does. */
function inRing(ring: Point[], x: number, y: number): boolean {
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++)
    if (onSegment(ring[j] as Point, ring[i] as Point, x, y)) return true;
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i] as Point;
    const [xj, yj] = ring[j] as Point;
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

function inRingStrict(ring: Point[], x: number, y: number): boolean {
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++)
    if (onSegment(ring[j] as Point, ring[i] as Point, x, y)) return false;
  return inRing(ring, x, y);
}

/** Inside any polygon, where the first ring is the outside and the others are holes. */
export function inPolygons(polys: Point[][][], x: number, y: number): boolean {
  return polys.some((rings) => {
    const [outer, ...holes] = rings;
    return outer !== undefined && inRing(outer, x, y) && !holes.some((h) => inRingStrict(h, x, y));
  });
}

function inKeep(pack: Pack, x: number, y: number): boolean {
  return (pack.keep ?? []).some((k) => inPolygons(k.polygons, x, y));
}

export function terraceAt(pack: Pack, option: string, x: number, y: number): PackTerrace | null {
  if (inKeep(pack, x, y)) return null;
  const o = (pack.options ?? []).find((q) => q.option === option);
  return o?.terraces.find((t) => inPolygons(t.polygons, x, y)) ?? null;
}

/** Height of the design surface of one option (absolute, CGVD2013): the terrace level inside a
 *  terrace and outside keep areas, else the existing ground. The same rule as
 *  slopepack.design.design_height_at. NaN where there is no data. */
export function designHeightAt(pack: Pack, t: Terrain, option: string | null, x: number, y: number): number {
  if (option !== null) {
    const terrace = terraceAt(pack, option, x, y);
    if (terrace) return terrace.level_m;
  }
  return elevationAt(pack, t, x, y);
}

/** Cut (+) or fill (-) at a point for an option, metres of existing minus design. */
export function cutAt(pack: Pack, t: Terrain, option: string, x: number, y: number): number | null {
  if (!terraceAt(pack, option, x, y)) return null;
  const d = elevationAt(pack, t, x, y) - designHeightAt(pack, t, option, x, y);
  return Number.isFinite(d) ? d : null;
}

type Terrain = Parameters<typeof elevationAt>[1];
