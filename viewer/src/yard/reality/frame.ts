// M8-02: frames. Splat centres are placed in float64 and made relative to the pack origin; float32 comes
// last, at the point of upload (spec §8, CLAUDE.md "only the viewer uses float32, relative to a local origin").
import { rotate, type Pose4, type Vec3 } from "./align.ts";

/** ARKit Y-up becomes right-handed X, -Z, Y; Z-up is unchanged. Same as `scan_fit.metric_z_up`. */
export function zUp(points: readonly Vec3[], axis: "Y" | "Z"): Vec3[] {
  return points.map(([x, y, z]) => (axis === "Y" ? [x, -z, y] : [x, y, z]));
}

/** Splat-frame centres (flat x, y, z) to pack-local float32, through the solved pose. */
export function localCentres(points: readonly Vec3[] | ArrayLike<number>, pose: Pose4): Float32Array {
  const flat = typeof points[0] === "number";
  const count = flat ? (points as ArrayLike<number>).length / 3 : (points as readonly Vec3[]).length;
  const out = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) {
    const p: Vec3 = flat
      ? [(points as ArrayLike<number>)[3 * i], (points as ArrayLike<number>)[3 * i + 1], (points as ArrayLike<number>)[3 * i + 2]]
      : (points as readonly Vec3[])[i];
    const r = rotate(pose.heading_deg, p);
    out[3 * i] = Math.fround(r[0] + pose.x);
    out[3 * i + 1] = Math.fround(r[1] + pose.y);
    out[3 * i + 2] = Math.fround(r[2] + pose.z);
  }
  return out;
}
