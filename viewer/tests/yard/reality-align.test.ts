// M8-02: four surveyed points fix the splat's four parameters (x, y, z, heading); no scale, no tilt.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fitControlPoints, type ControlPair } from "../../src/yard/reality/align.ts";

const fixture = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/reality_align.json", import.meta.url), "utf8")) as {
  origin: [number, number, number]; pose: { x: number; y: number; z: number; heading_deg: number };
  survey_sigma_m: number; surveyed: [number, number, number][]; delta_z_m: number[]; splat: [number, number, number][];
};
const DATE = "2026-12-02";
const pairs = (splat = fixture.splat): ControlPair[] =>
  splat.map((p, i) => ({ splat: p, surveyed: fixture.surveyed[i].map((v, k) => v - fixture.origin[k]) as [number, number, number] }));

test("four surveyed points recover the pose; the RMS and sigma are exact", () => {
  const fit = fitControlPoints(pairs(), { survey_sigma_m: fixture.survey_sigma_m, date: DATE });
  assert.equal(fit.status, "pass");
  const pose = fit.pose!;
  assert.ok(pose !== null);
  assert.ok(Math.abs(pose.x - 12.5) < 1e-9 && Math.abs(pose.y - 9.75) < 1e-9 && Math.abs(pose.z - 1.2) < 1e-9);
  assert.ok(Math.abs(pose.heading_deg - 30) < 1e-9);
  fit.residuals.forEach((r, i) => {
    assert.ok(Math.abs(r[0]) < 1e-9 && Math.abs(r[1]) < 1e-9, "horizontal residual is zero");
    assert.ok(Math.abs(r[2] - fixture.delta_z_m[i]) < 1e-9, "vertical residual equals the vertical offset");
  });
  assert.ok(Math.abs(fit.rms_m - 0.01) < 1e-12);
  assert.equal(fit.dof, 8);
  assert.ok(Math.abs(fit.sigma0_m - 0.007071067811865475) < 1e-12);
  assert.equal(fit.provenance.status, "inferred");
  assert.equal(fit.provenance.illustrative, true);
  assert.equal(fit.provenance.survey_sigma_m, 0.02);
  assert.equal(fit.provenance.date, DATE);
  assert.match(fit.provenance.source, /surveyed control points/);
  // vertical only: sqrt(4 * 0.01^2 / (4 - 1)); the error is all vertical, so this exceeds the pooled sigma0
  assert.ok(Math.abs((fit.provenance.sigma_v_m ?? NaN) - 0.011547005383792516) < 1e-12);
  assert.ok(Math.abs((fit.implied_scale ?? NaN) - 1) < 1e-12);
});

test("a splat at the wrong scale is refused as not metric, never rescaled", () => {
  const scaled = fixture.splat.map(p => p.map(v => v * 0.8) as [number, number, number]);
  const fit = fitControlPoints(pairs(scaled), { survey_sigma_m: 0.02, date: DATE });
  assert.equal(fit.status, "unknown");
  assert.equal(fit.pose, null);
  assert.match(fit.reason ?? "", /metric/);
});

test("points that sit on one spot cannot fix the heading", () => {
  const same = fixture.splat.map(p => [1, 2, p[2]] as [number, number, number]);
  const fit = fitControlPoints(pairs(same), { survey_sigma_m: 0.02, date: DATE });
  assert.equal(fit.status, "unknown");
  assert.match(fit.reason ?? "", /observable/);
});

test("fewer than four pairs is unknown", () => {
  const fit = fitControlPoints(pairs().slice(0, 3), { survey_sigma_m: 0.02, date: DATE });
  assert.equal(fit.status, "unknown");
  assert.match(fit.reason ?? "", /four/);
});

test("a point with a missing coordinate or a string is unknown, never a pass with NaN", () => {
  const short = pairs();
  short[1] = { splat: short[1].splat, surveyed: [1, 2] as unknown as [number, number, number] };
  assert.equal(fitControlPoints(short, { survey_sigma_m: 0.02, date: DATE }).status, "unknown");
  const text = pairs();
  text[0] = { splat: text[0].splat, surveyed: ["1", 2, 3] as unknown as [number, number, number] };
  assert.equal(fitControlPoints(text, { survey_sigma_m: 0.02, date: DATE }).status, "unknown");
});

test("surveyed points that still carry absolute EPSG:2955 coordinates are refused", () => {
  const absolute = fixture.splat.map((p, i) => ({ splat: p, surveyed: fixture.surveyed[i] as [number, number, number] }));
  const fit = fitControlPoints(absolute, { survey_sigma_m: 0.02, date: DATE });
  assert.equal(fit.status, "unknown");
  assert.match(fit.reason ?? "", /absolute/);
});

test("a 2 % scale error is refused even when the RMS is under 0.10 m", () => {
  const square: [number, number, number][] = [[0, 0, 0], [3, 0, 0], [3, 3, 0], [0, 3, 0]];
  const scaled = square.map(p => ({ splat: p, surveyed: [p[0] * 1.02 + 5, p[1] * 1.02 + 5, 0] as [number, number, number] }));
  const fit = fitControlPoints(scaled, { survey_sigma_m: 0.02, date: DATE });
  assert.ok(fit.rms_m < 0.10, "the RMS gate alone would pass this");
  assert.equal(fit.status, "unknown");
  assert.match(fit.reason ?? "", /not metric/);
  assert.ok(Math.abs((fit.implied_scale ?? NaN) - 1.02) < 1e-9);
});
