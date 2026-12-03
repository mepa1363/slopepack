// M8-02: fit a splat to surveyed control points with exactly four parameters (x, y, z, heading).
// No free scale, no tilt (CLAUDE.md, ADR 0012, ADR 0027): a splat whose scale is off by more than 1 % (or
// whose RMS exceeds 0.10 m) is refused here, never rescaled. Tilt is not checked: the splat must already be
// gravity-aligned. Pure float64 arithmetic; no three.js, no DOM.
export type Vec3 = [number, number, number];
export interface Pose4 { x: number; y: number; z: number; heading_deg: number }
/** `splat` is in the splat's own metric Z-up frame; `surveyed` is pack-local (origin removed), metres. */
export interface ControlPair { splat: Vec3; surveyed: Vec3 }

/** The same limit as the scan fit (ADR 0012). */
export const MAX_RMS_M = 0.10;
export const MIN_PAIRS = 4;
/** A splat whose horizontal spread differs from the survey by more than this is not metric. */
export const SCALE_TOLERANCE = 0.01;
/** A fitted translation beyond this means the surveyed points still carry absolute coordinates. */
export const MAX_TRANSLATION_M = 10_000;
/** Below this horizontal spread of the control points the heading is not observable. */
export const MIN_SPREAD_M = 1;

export interface RealityFit {
  status: "pass" | "unknown";
  pose: Pose4 | null;
  reason: string | null;
  /** surveyed minus placed, per pair, metres */
  residuals: Vec3[];
  rms_m: number;
  /** a-posteriori standard deviation per coordinate: sqrt(sum |r|^2 / dof) */
  sigma0_m: number;
  dof: number;
  provenance: {
    status: "inferred";
    illustrative: true;
    method: string;
    source: string;
    date: string;
    survey_sigma_m: number;
    /** vertical-only: sqrt(sum rz^2 / (n - 1)); the pooled sigma0 is for display */
    sigma_v_m: number | null;
  };
  /** Diagnostic only, never fitted: sqrt(surveyed spread / splat spread). Null when it cannot be formed. */
  implied_scale: number | null;
}

const METHOD = "closed-form 4-parameter fit (x, y, z, heading) to surveyed control points; no scale, no tilt";

const SOURCE = "surveyed control points picked in the splat";

function unknown(
  reason: string, survey: number, date: string, residuals: Vec3[] = [], rms = NaN, sigma0 = NaN, dof = 0, scale: number | null = null,
): RealityFit {
  return {
    status: "unknown", pose: null, reason, residuals, rms_m: rms, sigma0_m: sigma0, dof, implied_scale: scale,
    provenance: { status: "inferred", illustrative: true, method: METHOD, source: SOURCE, date, survey_sigma_m: survey, sigma_v_m: null },
  };
}

const finite3 = (v: unknown): v is Vec3 => Array.isArray(v) && v.length === 3 && v.every(c => typeof c === "number" && Number.isFinite(c));

export function rotate(heading_deg: number, [x, y, z]: Vec3): Vec3 {
  const a = (heading_deg * Math.PI) / 180, c = Math.cos(a), s = Math.sin(a);
  return [c * x - s * y, s * x + c * y, z];
}

export function fitControlPoints(pairs: readonly ControlPair[], options: { survey_sigma_m: number; date: string }): RealityFit {
  const survey = options.survey_sigma_m, date = options.date;
  if (!(survey > 0) || !Number.isFinite(survey)) throw new Error("the surveyed points need a positive sigma");
  if (pairs.length < MIN_PAIRS) return unknown(`at least four surveyed points are needed, got ${pairs.length}`, survey, date);
  if (!pairs.every(p => finite3(p.splat) && finite3(p.surveyed))) return unknown("every control point needs three finite numbers (x, y, z) on both sides", survey, date);
  const n = pairs.length;
  const mean = (pick: (p: ControlPair) => Vec3): Vec3 =>
    [0, 1, 2].map(k => pairs.reduce((sum, p) => sum + pick(p)[k], 0) / n) as Vec3;
  const ps = mean(p => p.splat), ss = mean(p => p.surveyed);
  let dot = 0, cross = 0, spread = 0, spreadSurvey = 0;
  for (const p of pairs) {
    const ax = p.splat[0] - ps[0], ay = p.splat[1] - ps[1], bx = p.surveyed[0] - ss[0], by = p.surveyed[1] - ss[1];
    dot += ax * bx + ay * by;
    cross += ax * by - ay * bx;
    spread += ax * ax + ay * ay;
    spreadSurvey += bx * bx + by * by;
  }
  if (Math.sqrt(spread / n) < MIN_SPREAD_M) return unknown("the heading is not observable: the splat points are within 1 m (RMS) of their centre", survey, date);
  const scale = Math.sqrt(spreadSurvey / spread);
  const heading = (Math.atan2(cross, dot) * 180) / Math.PI;
  const rotated = rotate(heading, ps);
  const pose: Pose4 = { x: ss[0] - rotated[0], y: ss[1] - rotated[1], z: ss[2] - rotated[2], heading_deg: ((heading % 360) + 360) % 360 };
  if (Math.hypot(pose.x, pose.y, pose.z) > MAX_TRANSLATION_M) {
    return unknown("the surveyed points look absolute: remove the pack origin before fitting (float32 would lose centimetres)", survey, date, [], NaN, NaN, 0, scale);
  }
  const residuals = pairs.map(p => {
    const placed = rotate(heading, p.splat);
    return [p.surveyed[0] - (placed[0] + pose.x), p.surveyed[1] - (placed[1] + pose.y), p.surveyed[2] - (placed[2] + pose.z)] as Vec3;
  });
  const sumSq = residuals.reduce((sum, r) => sum + r[0] * r[0] + r[1] * r[1] + r[2] * r[2], 0);
  const dof = 3 * n - 4;
  const rms = Math.sqrt(sumSq / n), sigma0 = Math.sqrt(sumSq / dof);
  if (!(rms <= MAX_RMS_M)) {
    return unknown("the splat is not metric, or the picked points are wrong: the RMS residual exceeds 0.10 m", survey, date, residuals, rms, sigma0, dof, scale);
  }
  if (Math.abs(scale - 1) > SCALE_TOLERANCE) {
    return unknown(`the splat is not metric: its horizontal spread differs from the survey by a factor of ${scale.toFixed(4)}`, survey, date, residuals, rms, sigma0, dof, scale);
  }
  const sigmaV = Math.sqrt(residuals.reduce((sum, r) => sum + r[2] * r[2], 0) / (n - 1));
  return {
    status: "pass", pose, reason: null, residuals, rms_m: rms, sigma0_m: sigma0, dof, implied_scale: scale,
    provenance: { status: "inferred", illustrative: true, method: METHOD, source: SOURCE, date, survey_sigma_m: survey, sigma_v_m: sigmaV },
  };
}
