// M8-01: positions for the scan placed by the 4-parameter fit (ADR 0012). Points arrive in the pack-local
// metre frame (east, north, up), rounded to 1 mm by the packager. Only this last step uses float32.
export type ScanPoint = readonly [number, number, number];

/** Blue-green, so it is never mistaken for the manual aligned-scan overlay (orange). */
export const FITTED_SCAN_COLOUR = 0x2a9d8f;

export interface ScanAccuracy {
  sigma_v_m: number;
  sigma_h_m: number | null;
  independent_accuracy_status: "pass" | "unknown";
}

/** The layer's label: the sigma from the pack, and whether absolute accuracy was checked. */
export function fittedScanLabel(scan: ScanAccuracy): string {
  const h = scan.sigma_h_m === null ? "horizontal unknown" : `±${scan.sigma_h_m.toFixed(2)} m horizontal`;
  const checked = scan.independent_accuracy_status === "pass" ? "checked against survey" : "accuracy unverified";
  return `Fitted scan, ±${scan.sigma_v_m.toFixed(2)} m vertical, ${h}, ${checked}`;
}

/** Pack-local [x, y, z] (east, north, up) to three.js [x, z, -y]. */
export function scanPositions(points: readonly ScanPoint[]): Float32Array {
  const out = new Float32Array(points.length * 3);
  points.forEach(([x, y, z], i) => out.set([x, z, -y], i * 3));
  return out;
}
