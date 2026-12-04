// Per-axis triplanar normal blend. Pure numbers, so node can test it. The material graph
// (materials/realistic.ts) samples the same three planes; this is the blend those samples use.
// A sample is a tangent-space normal, unpacked (rgb * 2 - 1). Weights are |n| / sum(|n|).

export type Vec3 = [number, number, number];

const signOr = (v: number): number => (v < 0 ? -1 : 1);

/**
 * World normal from the three projection-axis samples.
 * X is sampled on YZ, Y on ZX, Z on XY — the same planes as three's `triplanarTexture`.
 * A flat sample (0, 0, 1) on an upward face returns the geometric normal.
 */
export function triplanarAxisNormal(normal: Vec3, sampleX: Vec3, sampleY: Vec3, sampleZ: Vec3): Vec3 {
  const ax = Math.abs(normal[0]), ay = Math.abs(normal[1]), az = Math.abs(normal[2]);
  const sum = ax + ay + az || 1;
  const wx = ax / sum, wy = ay / sum, wz = az / sum;
  // Tangent, bitangent, then the projection axis (with the face's sign).
  const x: Vec3 = [signOr(normal[0]) * sampleX[2], sampleX[0], sampleX[1]];
  const y: Vec3 = [sampleY[1], signOr(normal[1]) * sampleY[2], sampleY[0]];
  const z: Vec3 = [sampleZ[0], sampleZ[1], signOr(normal[2]) * sampleZ[2]];
  const blended: Vec3 = [
    x[0] * wx + y[0] * wy + z[0] * wz,
    x[1] * wx + y[1] * wy + z[1] * wz,
    x[2] * wx + y[2] * wy + z[2] * wz,
  ];
  const len = Math.hypot(blended[0], blended[1], blended[2]) || 1;
  return [blended[0] / len, blended[1] / len, blended[2] / len];
}
