// Run with: node --test tests/yard/correction-report.test.ts
import assert from "node:assert/strict";
import test from "node:test";
import { reportModel } from "../../src/yard/hud/correction-report-model.ts";
import type { DrawReport } from "../../src/yard/interact/freehand.ts";
import * as copy from "../../src/yard/hud/copy.ts";
import { length1 } from "../../src/yard/hud/format.ts";

const report: DrawReport = {
  headline: "Cleaned up a closed shape, 4.0 m by 6.0 m.",
  closed: true, gap_m: 0.1, kept_raw: false, total_change_m: 0.18,
  corrections: [{ step: "smooth", words: "Smoothed the wobble (up to 0.12 m).", size_m: 0.12 }, { step: "square", words: "Squared the corners.", size_m: 0.06 }],
  flags: ["A corner is 4° off square, so I left it."],
};

test("the engine's words pass through untouched, in order", () => {
  const m = reportModel(report);
  assert.equal(m.headline, report.headline);
  assert.deepEqual(m.changes, ["Smoothed the wobble (up to 0.12 m).", "Squared the corners."]);
  assert.deepEqual(m.flags, report.flags);
});

test("a stroke that needed no correction says so in the house words, not in an empty list", () => {
  const m = reportModel({ ...report, corrections: [], flags: [] });
  assert.deepEqual(m.changes, []);
  assert.equal(m.noChanges, copy.drawNoChanges);
});

test("a kept raw stroke says so; a closed shape and an open line get their own hint", () => {
  assert.equal(reportModel({ ...report, kept_raw: true }).keptRaw, copy.drawKeptRaw);
  assert.equal(reportModel(report).keptRaw, null);
  assert.equal(reportModel(report).hint, copy.drawHintClosed);
  assert.equal(reportModel({ ...report, closed: false }).hint, copy.drawHintOpen(length1(0.1)));
});

test("the open-line hint carries the engine's gap, formatted once", () => {
  assert.equal(copy.drawHintOpen("0.6 m"), "The ends are 0.6 m apart, so this stays a line: a fence or a path.");
});
