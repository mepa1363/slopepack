import clip from "polygon-clipping";
import intersects from "robust-segment-intersect";

const absArea = (ring) =>
  Math.abs(
    ring.reduce((sum, a, i) => {
      const b = ring[(i + 1) % ring.length];
      return sum + a[0] * b[1] - a[1] * b[0];
    }, 0),
  ) / 2;

export function groundSupport(points, pack, terrain) {
  if (
    points.length < 3 ||
    points.length > 64 ||
    points.some(
      (p) => !Array.isArray(p) || p.length !== 2 || !p.every(Number.isFinite),
    )
  )
    throw Error("Invalid outline.");
  const area = absArea(points);
  if (area < 0.01) throw Error("Footprint has no usable area.");
  for (let i = 0; i < points.length; i++) {
    const next = points[(i + 1) % points.length];
    if (Math.hypot(next[0] - points[i][0], next[1] - points[i][1]) < 0.001)
      throw Error("Repeated corner.");
    for (let j = i + 2; j < points.length; j++) {
      if (i === 0 && j === points.length - 1) continue;
      if (
        intersects(points[i], next, points[j], points[(j + 1) % points.length])
      )
        throw Error("Footprint crosses itself.");
    }
  }
  if (
    !pack.layers.parcel.polygons.length ||
    clip.difference([points], pack.layers.parcel.polygons).length
  )
    throw Error("Full parcel support is unavailable.");
  for (const region of [...pack.layers.footprints, ...(pack.keep ?? [])])
    if (clip.intersection([points], region.polygons).length)
      throw Error("Overlaps a building or protected footprint.");
  const { x0, y0, cell, width, height, z, status } = terrain;
  const es = points.map((p) => p[0]),
    ns = points.map((p) => p[1]);
  if (
    Math.min(...es) < x0 ||
    Math.max(...es) > x0 + (width - 1) * cell ||
    Math.max(...ns) > y0 ||
    Math.min(...ns) < y0 - (height - 1) * cell
  )
    throw Error("Footprint exceeds terrain coverage.");
  const minC = Math.floor((Math.min(...es) - x0) / cell),
    maxC = Math.ceil((Math.max(...es) - x0) / cell) - 1;
  const minR = Math.floor((y0 - Math.max(...ns)) / cell),
    maxR = Math.ceil((y0 - Math.min(...ns)) / cell) - 1;
  if (minC < 0 || minR < 0 || maxC >= width - 1 || maxR >= height - 1)
    throw Error("Footprint exceeds terrain coverage.");
  let measuredArea = 0,
    highest = -Infinity;
  for (let r = minR; r <= maxR; r++)
    for (let c = minC; c <= maxC; c++) {
      const e = x0 + c * cell,
        n = y0 - r * cell,
        i = r * width + c;
      const intersection = clip.intersection(
        [points],
        [
          [
            [e, n],
            [e + cell, n],
            [e + cell, n - cell],
            [e, n - cell],
          ],
        ],
      );
      if (!intersection.length) continue;
      const corners = [i, i + 1, i + width, i + width + 1];
      if (corners.some((k) => status[k] !== 1 || !Number.isFinite(z[k])))
        throw Error("Part of this footprint has unknown or inferred terrain.");
      for (const polygon of intersection)
        measuredArea +=
          absArea(polygon[0]) -
          polygon.slice(1).reduce((s, h) => s + absArea(h), 0);
      highest = Math.max(highest, ...corners.map((k) => z[k]));
    }
  if (
    !Number.isFinite(highest) ||
    Math.abs(measuredArea - area) > 1e-6 * Math.max(1, area)
  )
    throw Error("Incomplete footprint coverage.");
  return { area, highest };
}
export function readPoints(draft, origin) {
  if (
    draft.kind !== "deck-footprint" ||
    draft.version !== 1 ||
    draft.crs !== origin.crs ||
    draft.vertical_datum !== origin.vdatum ||
    ["e", "n", "h"].some((key) => draft.origin?.[key] !== origin[key]) ||
    !Array.isArray(draft.corners_en_m)
  )
    throw Error("Choose a saved footprint in this property frame.");
  if (
    draft.corners_en_m.some(
      (p) => !Array.isArray(p) || p.length !== 2 || !p.every(Number.isFinite),
    )
  )
    throw Error("Invalid projected corner.");
  return draft.corners_en_m.map((p) => [p[0] - origin.e, p[1] - origin.n]);
}
