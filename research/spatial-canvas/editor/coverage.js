import intersects from "robust-segment-intersect";
import clip from "polygon-clipping";

export function pointWithin(bounds, [x, y], margin = 0) {
  return (
    x >= bounds[0] + margin &&
    y >= bounds[1] + margin &&
    x <= bounds[2] - margin &&
    y <= bounds[3] - margin
  );
}

// Reject touching the conservative missing-quad envelope as well as entering it.
// A footprint enclosing the hole can have all its vertices and edges outside it.
export function checkObservedFootprint(o, coverage) {
  const margin =
    o.kind === "path" ? o.width / 2 : o.kind === "furniture" ? 0.65 : 0;
  const [x0, y0, x1, y1] = coverage.unsupportedBounds;
  const rect = [x0 - margin, y0 - margin, x1 + margin, y1 + margin];
  const ring = [
    [rect[0], rect[1]],
    [rect[2], rect[1]],
    [rect[2], rect[3]],
    [rect[0], rect[3]],
  ];
  const closed = ["deck", "area"].includes(o.kind);
  const edges = closed ? [...o.points, o.points[0]] : o.points;
  if (
    o.points.some(
      (p) =>
        !pointWithin(coverage.safeBounds, p, margin) || pointWithin(rect, p),
    ) ||
    edges.some(
      (p, i) =>
        i > 0 &&
        ring.some((a, j) => intersects(edges[i - 1], p, a, ring[(j + 1) % 4])),
    ) ||
    (closed && clip.intersection([o.points], [ring]).length)
  )
    throw Error(
      "Proposal withheld. Part of the footprint lacks observed ground support.",
    );
}
