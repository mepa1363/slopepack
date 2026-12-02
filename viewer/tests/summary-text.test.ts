import test from "node:test";
import assert from "node:assert/strict";
import { quantityLine, summaryLines } from "../src/studio/summary-text.ts";

const q = (value: number | null, unit: string, low?: number, high?: number, reason?: string) =>
  ({ value, low, high, unit, status: value == null ? "unknown" : "designed", prov: ["options"], method: "t", reason }) as never;
const count = (n: number) => q(n, "count");

test("soil shows its range and the area one decimal", () => {
  const s = summaryLines({
    soil_to_add_m3: q(81.08, "m3", 55.6, 106.56), usable_area_m2: q(17.28, "m2"),
    checks: { passed: count(2), failed: count(0), unknown: count(1), placeholder: count(1) },
  });
  assert.equal(s.soil, "81.1 m³ (55.6 to 106.6)");
  assert.equal(s.usable, "17.3 m²");
  assert.equal(s.checks, "2 pass, 1 unknown");
  assert.match(s.placeholderNote ?? "", /^1 unknown check rests on a placeholder rule\./);
});

test("an unknown quantity says why, and zero counts are left out", () => {
  assert.equal(quantityLine(q(null, "m3", undefined, undefined, "no ground under it")), "unknown · no ground under it");
  const summary = {
    soil_to_add_m3: q(0, "m3", 0, 1), usable_area_m2: q(112, "m2"),
    checks: { passed: count(3), failed: count(0), unknown: count(0), placeholder: count(0) },
  };
  const s = summaryLines(summary);
  assert.equal(s.soil, "0.0 m³ (0.0 to 1.0)");
  assert.equal(s.checks, "3 pass");
  assert.equal(s.placeholderNote, null);
  const none = summaryLines({ ...summary, checks: { passed: count(0), failed: count(0), unknown: count(0), placeholder: count(0) } } as never);
  assert.equal(none.checks, "No checks yet");
});
