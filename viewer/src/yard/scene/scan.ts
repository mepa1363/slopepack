// M8-01: positions for the scan placed by the 4-parameter fit (ADR 0012). Points arrive in the pack-local
// metre frame (east, north, up), rounded to 1 mm by the packager. Only this last step uses float32.
export type ScanPoint = readonly [number, number, number];

/** Pack-local [x, y, z] (east, north, up) to three.js [x, z, -y]. */
export function scanPositions(points: readonly ScanPoint[]): Float32Array {
  const out = new Float32Array(points.length * 3);
  points.forEach(([x, y, z], i) => out.set([x, z, -y], i * 3));
  return out;
}
