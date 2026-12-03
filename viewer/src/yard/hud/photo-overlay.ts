// Photo overlay (M7-03, ADR 0026): the pose response as SVG path strings and a pill, or the reason.
// Pure, so the strings are unit-tested; the photo view only draws what this returns. The overlay is
// an illustration, so a drawn overlay always carries the "Illustrative" pill, and an unknown pose
// draws nothing, whatever lines the response holds.
import * as copy from "./copy.ts";

export interface PoseLine {
  id: string;
  kind: "object" | "stamp" | "paint";
  /** Photo pixels: [column, row]. */
  points: [number, number][];
}

export interface PoseResponse {
  status: "inferred" | "unknown";
  reason: string | null;
  label: "illustrative";
  lines: PoseLine[];
  /** Design parts the overlay does not draw (`features`, `plants`). */
  omitted?: string[];
  /** ADR 0026: the error on pairs the solve did not use, and the limit for this photo's size, in photo pixels. */
  held_out_px?: number | null;
  gate_px?: number;
  fit_rms_px?: number | null;
}

export interface OverlayPath {
  id: string;
  kind: PoseLine["kind"];
  d: string;
}

export type OverlayModel =
  | { status: "inferred"; paths: OverlayPath[]; pill: string }
  | { status: "unknown"; paths: []; pill: null; reason: string };

const px = (n: number): string => (Math.round(n * 10) / 10).toString();

/** One open polyline as `M x y L x y ...`; fewer than two finite points draws nothing. */
export function pathData(points: readonly [number, number][]): string | null {
  const finite = points.filter(([u, v]) => Number.isFinite(u) && Number.isFinite(v));
  if (finite.length < 2) return null;
  return finite.map(([u, v], k) => `${k === 0 ? "M" : "L"}${px(u)} ${px(v)}`).join(" ");
}

/** The held-out error line, or null when the response carries none. */
export function heldOutText(response: PoseResponse): string | null {
  if (typeof response.held_out_px !== "number" || typeof response.gate_px !== "number") return null;
  return copy.photoHeldOut(response.held_out_px.toFixed(1), response.gate_px.toFixed(1));
}

/** The gate is applied here as well as in the engine: `inferred` without a passing held-out error is `unknown`. */
const passesGate = (r: PoseResponse): boolean =>
  r.held_out_px === undefined && r.gate_px === undefined
    ? true // an older response with no gate fields: the engine's status stands
    : typeof r.held_out_px === "number" && typeof r.gate_px === "number" && r.held_out_px <= r.gate_px;

export function overlayModel(response: PoseResponse): OverlayModel {
  if (response.status !== "inferred" || !passesGate(response)) {
    return { status: "unknown", paths: [], pill: null, reason: response.reason || copy.photoNoMatch };
  }
  if (response.label !== "illustrative") throw new Error("a photo overlay must be labelled illustrative");
  const paths: OverlayPath[] = [];
  for (const line of response.lines) {
    const d = pathData(line.points);
    if (d !== null) paths.push({ id: line.id, kind: line.kind, d });
  }
  return { status: "inferred", paths, pill: copy.photoIllustrative };
}
