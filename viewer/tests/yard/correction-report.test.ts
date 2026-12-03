// Run with: node --test tests/yard/correction-report.test.ts
// The reports are the engine's real output (tests/test_yard_drawing_fixture.py keeps the file current).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { reportModel } from "../../src/yard/hud/correction-report-model.ts";
import * as copy from "../../src/yard/hud/copy.ts";

const fixture = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/drawing/reports.json", import.meta.url), "utf8"));

test("the engine's headline, corrections and flags pass through untouched, in order", () => {
  const p = fixture.closed_cleaned;
  const m = reportModel(p);
  assert.equal(m.headline, "Your sketch is 4.1 m wide. We cleaned the edges.");
  assert.deepEqual(m.changes, p.report.corrections.map((c: { words: string }) => c.words));
  assert.equal(m.changes.length, 4);
  assert.deepEqual(m.flags, p.report.flags);
  assert.equal(m.noChanges, null);
});

test("what the shape can become comes from the engine's allowed kinds", () => {
  assert.equal(reportModel(fixture.closed_cleaned).canBe, "This can be a deck, pergola, fire pit or planting bed.");
  assert.equal(reportModel(fixture.open_line).canBe, "This can be a fence.");
});

test("a kept stroke shows the engine's headline and its one correction, and no invented lines", () => {
  const m = reportModel(fixture.closed_kept_raw);
  assert.equal(m.headline, "Your sketch is 4.1 m wide. We kept your stroke as you drew it.");
  assert.deepEqual(m.changes, ["Closed a 0.22 m gap between your start and finish."]);
  assert.equal(m.noChanges, null);
});

test("the clean-up found nothing to change: said once, in house words", () => {
  const p = JSON.parse(JSON.stringify(fixture.closed_cleaned));
  p.report.corrections = [];
  assert.equal(reportModel(p).noChanges, copy.drawNoChanges);
});

test("an unknown kind still reads as words", () => {
  const p = { report: fixture.open_line.report, allowed_kinds: ["play_area", "bench"] };
  assert.equal(reportModel(p).canBe, "This can be a play area or bench.");
});
