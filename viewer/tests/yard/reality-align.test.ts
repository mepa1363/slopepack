// M8-02: four surveyed points fix the splat's four parameters (x, y, z, heading); no scale, no tilt.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fitControlPoints, type ControlPair } from "../../src/yard/reality/align.ts";

const fixture = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/reality_align.json", import.meta.url), "utf8")) as {
  origin: [number, number, number]; pose: { x: number; y: number; z: number; heading_deg: number };
  survey_sigma_m: number; surveyed: [number, number, number][]; delta_z_m: number[]; splat: [number, number, number][];
};
const pairs = (splat = fixture.splat): ControlPair[] =>
  splat.map((p, i) => ({ splat: p, surveyed: fixture.surveyed[i].map((v, k) => v - fixture.origin[k]) as [number, number, number] }));

test("four surveyed points recover the pose; the RMS and sigma are exact", () => {
  const fit = fitControlPoints(pairs(), { survey_sigma_m: fixture.survey_sigma_m });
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
});

test("a splat at the wrong scale is refused as not metric, never rescaled", () => {
  const scaled = fixture.splat.map(p => p.map(v => v * 0.8) as [number, number, number]);
  const fit = fitControlPoints(pairs(scaled), { survey_sigma_m: 0.02 });
  assert.equal(fit.status, "unknown");
  assert.equal(fit.pose, null);
  assert.match(fit.reason ?? "", /metric/);
});

test("points that sit on one spot cannot fix the heading", () => {
  const same = fixture.splat.map(p => [1, 2, p[2]] as [number, number, number]);
  const fit = fitControlPoints(pairs(same), { survey_sigma_m: 0.02 });
  assert.equal(fit.status, "unknown");
  assert.match(fit.reason ?? "", /observable/);
});

test("fewer than four pairs is unknown", () => {
  const fit = fitControlPoints(pairs().slice(0, 3), { survey_sigma_m: 0.02 });
  assert.equal(fit.status, "unknown");
  assert.match(fit.reason ?? "", /four/);
});
