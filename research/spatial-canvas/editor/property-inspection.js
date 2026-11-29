import * as THREE from "three";
import clip from "polygon-clipping";
import { groundSupport } from "./property-support.js";

// The full body square must fit on a source-backed surface. Inspect ground
// and deck separately when an unresolved ledge separates them.
export function inspectSupport(
  e,
  n,
  { deck, pack, terrain, heightAt },
  previous = null,
) {
  const r = 0.22;
  const square = [
    [Math.min(e, previous?.e ?? e) - r, Math.min(n, previous?.n ?? n) - r],
    [Math.max(e, previous?.e ?? e) + r, Math.min(n, previous?.n ?? n) - r],
    [Math.max(e, previous?.e ?? e) + r, Math.max(n, previous?.n ?? n) + r],
    [Math.min(e, previous?.e ?? e) - r, Math.max(n, previous?.n ?? n) + r],
  ];
  groundSupport(square, pack, terrain);
  const touches = clip.intersection([square], [deck.points]).length > 0;
  if (touches && clip.difference([square], [deck.points]).length)
    throw Error("Deck edge. Choose ground or deck inspection explicitly.");
  const z = touches ? deck.level : heightAt(e, n);
  if (!Number.isFinite(z))
    throw Error("No confirmed ground under this position.");
  return { e, n, z, surface: touches ? "deck" : "ground" };
}
export function inspectionStart(side, context) {
  const ring = context.deck.points;
  const triangles = THREE.ShapeUtils.triangulateShape(
    ring.map(([x, y]) => new THREE.Vector2(x, y)),
    [],
  );
  const candidates = [];
  if (side === "deck") {
    const middle = ring.reduce(
      (p, q) => [p[0] + q[0] / ring.length, p[1] + q[1] / ring.length],
      [0, 0],
    );
    candidates.push([...middle, 0]);
    for (const face of triangles) {
      const [e, n] = face.reduce(
        (p, i) => [p[0] + ring[i][0] / 3, p[1] + ring[i][1] / 3],
        [0, 0],
      );
      candidates.push([e, n, 0]);
    }
  } else {
    for (let i = 0; i < ring.length; i++) {
      const a = ring[i],
        b = ring[(i + 1) % ring.length],
        dx = b[0] - a[0],
        dy = b[1] - a[1],
        length = Math.hypot(dx, dy);
      for (const offset of [1, -1, 1.5, -1.5]) {
        const e = (a[0] + b[0]) / 2 + (offset * dy) / length,
          n = (a[1] + b[1]) / 2 - (offset * dx) / length;
        candidates.push([
          e,
          n,
          Math.atan2((a[0] + b[0]) / 2 - e, (a[1] + b[1]) / 2 - n),
        ]);
      }
    }
  }
  for (const [e, n, yaw] of candidates) {
    try {
      const p = inspectSupport(e, n, context);
      if (p.surface === side) return { ...p, yaw };
    } catch {
      /* Search the remaining source-backed positions. */
    }
  }
  throw Error("No supported " + side + " inspection position.");
}
export function inspectMove(from, distance, context) {
  const count = Math.ceil(Math.abs(distance) / 0.04);
  let last = from;
  for (let i = 1; i <= count; i++) {
    const e = from.e + (Math.sin(from.yaw) * distance * i) / count;
    const n = from.n + (Math.cos(from.yaw) * distance * i) / count;
    const next = inspectSupport(e, n, context, last);
    if (next.surface !== from.surface || Math.abs(next.z - last.z) > 0.21)
      throw Error("Walk stopped at a ledge.");
    last = { ...next, yaw: from.yaw };
  }
  return last;
}
export function scanRegistrationCheck(attribute, matrix, toleranceM = 0.01) {
  // Compare tested display coordinates to the archive's checksummed, already-
  // placed scan. The result detects display offsets, not field alignment.
  const checks = Math.min(12, attribute.count);
  let sum = 0,
    maxM = 0;
  for (let i = 0; i < checks; i++) {
    const row = Math.floor(
      (i * (attribute.count - 1)) / Math.max(1, checks - 1),
    );
    const expected = new THREE.Vector3().fromBufferAttribute(attribute, row);
    const d = expected.distanceTo(expected.clone().applyMatrix4(matrix));
    sum += d * d;
    maxM = Math.max(maxM, d);
  }
  return {
    checks,
    maxM,
    rmseM: checks ? Math.sqrt(sum / checks) : null,
    thresholdM: toleranceM,
    result: checks && maxM <= toleranceM ? "display-aligned" : "mesh-only",
    reference:
      "checksummed archive placement; physical registration unverified",
  };
}
