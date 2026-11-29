// The walk footprint and support surfaces use ENU metres from the command engine.
import { pointWithin } from "./coverage.js";
const bodyRadius = 0.22;
const maxRise = 0.21;
const eyeHeight = 1.65;
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);

function segmentDistance(p, a, b) {
  const dx = b[0] - a[0],
    dy = b[1] - a[1];
  const t = Math.max(
    0,
    Math.min(
      1,
      ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy || 1),
    ),
  );
  return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
}
function inside(p, points) {
  let result = false;
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const a = points[i],
      b = points[j];
    if (
      a[1] > p[1] !== b[1] > p[1] &&
      p[0] < ((b[0] - a[0]) * (p[1] - a[1])) / (b[1] - a[1]) + a[0]
    )
      result = !result;
  }
  return result;
}

export function support(site, objects, p, unknown) {
  const [e, n] = p;
  const [xmin, ymin, xmax, ymax] = site.bounds;
  if (
    e < xmin + bodyRadius ||
    e > xmax - bodyRadius ||
    n < ymin + bodyRadius ||
    n > ymax - bodyRadius
  )
    return { blocked: "Site boundary" };
  if (
    unknown &&
    (!pointWithin(unknown.safeBounds, p, bodyRadius) ||
      pointWithin(unknown.unsupportedBounds, p, -bodyRadius))
  )
    return { blocked: "Unknown ground support" };
  const home = site.house.footprint;
  if (
    inside(p, home) ||
    home.some(
      (a, i) =>
        segmentDistance(p, a, home[(i + 1) % home.length]) <= bodyRadius,
    )
  )
    return { blocked: "House" };
  if (segmentDistance(p, ...site.contextWall.line) <= bodyRadius + 0.1)
    return { blocked: "Study wall" };
  if (
    site.vegetation.some(
      (tree) => dist(p, [tree.east, tree.north]) < bodyRadius + 0.2,
    )
  )
    return { blocked: "Tree trunk" };
  for (const o of objects.filter((o) => o.kind === "furniture")) {
    const [x, y] = o.points[0];
    if (
      Math.abs(e - x) <= 0.6 + bodyRadius &&
      Math.abs(n - y) <= 0.25 + bodyRadius
    )
      return { blocked: "Bench" };
  }
  let z = e * site.slope,
    surface = "terrain";
  for (const o of objects) {
    if (o.kind === "deck" || o.kind === "area") {
      if (inside(p, o.points)) {
        const level = o.level ?? o.gradeLevel ?? e * site.slope + 0.025;
        if (level >= z) {
          z = level;
          surface = o.id;
        }
      }
    } else if (
      o.kind === "path" &&
      o.points.some(
        (a, i) =>
          i > 0 && segmentDistance(p, o.points[i - 1], a) <= o.width / 2,
      )
    ) {
      const level = e * site.slope + 0.035;
      if (level >= z) {
        z = level;
        surface = o.id;
      }
    }
  }
  return { z, surface };
}

export function advance(site, objects, from, delta, unknown) {
  const length = Math.hypot(...delta);
  const count = Math.max(1, Math.ceil(length / 0.04));
  let last = from;
  for (let i = 1; i <= count; i++) {
    const xy = [
      from.e + (delta[0] * i) / count,
      from.n + (delta[1] * i) / count,
    ];
    const floor = support(site, objects, xy, unknown);
    if (floor.blocked || Math.abs(last.z - floor.z) > maxRise + 1e-8)
      return { ...last, blocked: floor.blocked || "Ledge · approach by steps" };
    last = { e: xy[0], n: xy[1], ...floor };
  }
  return last;
}

export function accessTreads(site, deck) {
  const points = deck.points;
  const [a, b] = points;
  const length = dist(a, b);
  if (length < 1.05)
    throw Error("Choose a deck with a first edge at least 1.05 m long.");
  const winding = Math.sign(
    points.reduce((sum, p, i) => {
      const q = points[(i + 1) % points.length];
      return sum + p[0] * q[1] - q[0] * p[1];
    }, 0),
  );
  const tangent = [(b[0] - a[0]) / length, (b[1] - a[1]) / length];
  const normal = [tangent[1] * winding, -tangent[0] * winding];
  const point = (across, out) => [
    (a[0] + b[0]) / 2 + tangent[0] * across + normal[0] * out,
    (a[1] + b[1]) / 2 + tangent[1] * across + normal[1] * out,
  ];
  // Steep or very tall access needs an explicitly designed stair, beyond this prototype.
  const rise = deck.level - point(0, 0)[0] * site.slope;
  const count = Math.ceil(rise / 0.16);
  if (count < 2 || count > 14)
    throw Error("Deck rise is outside the access-step study range.");
  const treads = [];
  let previous = deck.level;
  for (let i = 1; i < count; i++) {
    const start = (i - 1) * 0.32,
      end = i * 0.32;
    const ring = [
      point(-0.5, start),
      point(0.5, start),
      point(0.5, end),
      point(-0.5, end),
    ];
    const level = Math.max(
      deck.level - (i * rise) / count,
      ...ring.map(([x]) => x * site.slope + 0.005),
    );
    if (level >= previous || previous - level > maxRise)
      throw Error("This slope needs a different access edge.");
    treads.push({
      ...deck,
      id: deck.id + "-tread-" + i,
      points: ring,
      level,
      source: "conceptual access tread",
      locked: false,
      strokeId: null,
    });
    previous = level;
  }
  if (
    Math.abs(previous - point(0, (count - 1) * 0.32)[0] * site.slope) > maxRise
  )
    throw Error("Foot of steps has an unsupported rise.");
  return treads;
}

export function walkPose(position, yaw) {
  const eye = [position.e, position.n, position.z + eyeHeight];
  return {
    id: "walk",
    eye,
    target: [eye[0] + Math.sin(yaw), eye[1] + Math.cos(yaw), eye[2] - 0.08],
    up: [0, 0, 1],
    fovY: 58,
    near: 0.08,
    far: 150,
  };
}

// Regenerate dependent treads inside the same transaction as their parent edit.
export function maintainAccess(site, objects, commands) {
  const result = [];
  for (const cmd of commands) {
    result.push(cmd);
    if (
      ![
        "MoveObject",
        "UpdateObject",
        "SetMaterial",
        "DeleteProposedObject",
      ].includes(cmd.type)
    )
      continue;
    const deck = objects.find((o) => o.id === cmd.id && o.kind === "deck");
    if (!deck) continue;
    const treads = objects.filter(
      (o) =>
        o.source === "conceptual access tread" &&
        o.id.startsWith(deck.id + "-tread-"),
    );
    if (
      !treads.length ||
      (cmd.value && Object.keys(cmd.value).every((k) => k === "locked"))
    )
      continue;
    result.push(
      ...treads.map((o) => ({ type: "DeleteProposedObject", id: o.id })),
    );
    if (cmd.type !== "DeleteProposedObject")
      result.push(
        ...accessTreads(site, { ...deck, ...cmd.value }).map((value) => ({
          type: "CreateObject",
          value,
        })),
      );
  }
  return result;
}
