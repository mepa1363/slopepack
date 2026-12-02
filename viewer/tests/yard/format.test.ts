// M2-12: number formatters and badges (UI guide §6). The plan's table is verbatim.
import test from "node:test";
import assert from "node:assert/strict";
import * as copy from "../../src/yard/hud/copy.ts";
import {
  areaInt, chipRange, haulLine, height1, height2, heightSigma, length1, preview, rangeLine, size, slopeInt, time24, unknown, volume,
} from "../../src/yard/hud/format.ts";
import { checkGlyph, statusBadge } from "../../src/yard/hud/badges.ts";

test("the plan's table", () => {
  assert.equal(volume(18.04), "18.0 m³");
  assert.equal(rangeLine(15.8, 20.2, "m³"), "likely 15.8 to 20.2 m³");
  assert.equal(preview(volume(18.04)), "~18.0 m³");
});

test("unknown is the word, never a dash or a zero", () => {
  for (const f of [volume, height1, height2, length1, areaInt, slopeInt]) {
    for (const v of [null, undefined, NaN]) {
      const text = f(v as number | null);
      assert.ok(!/^(0|–|-|—)?(\.0+)?( ?(m³|m²|m|%))?$/.test(text), text);
      assert.match(text, /^Not known/);
    }
  }
  assert.equal(unknown("the City rule is not confirmed yet"), "Not known: the City rule is not confirmed yet");
  assert.equal(rangeLine(null, 20, "m³"), copy.unknown(copy.noReason));
  assert.equal(chipRange(3.1, null), copy.rangeNotKnown); // a volume never shows without its range
  assert.equal(chipRange(4.1, 3.1), copy.rangeNotKnown);
});

test("a real zero is a zero, and negative zero is not shown", () => {
  assert.equal(volume(0), "0.0 m³");
  assert.equal(volume(-0.04), "0.0 m³");
  assert.equal(slopeInt(0), "0%");
});

test("quantities follow UI guide 6.1", () => {
  assert.equal(height2(0.6), "0.60 m");
  assert.equal(height1(0.6), "0.6 m");
  assert.equal(length1(5), "5.0 m");
  assert.equal(size(5, 4), "5.0 × 4.0 m");
  assert.equal(areaInt(119.6), "120 m²");
  assert.equal(slopeInt(20.04), "20%");
  assert.equal(time24(16, 0), "16:00");
  assert.equal(time24(6, 5), "06:05");
});

test("the chip range uses an en dash", () => {
  assert.equal(chipRange(3.1, 4.1), "(3.1–4.1)");
});

test("badge letters, words and glyphs", () => {
  assert.deepEqual(
    ["measured", "user-confirmed", "inferred", "designed", "preview", "unknown"].map(s => statusBadge(s).letter),
    ["M", "C", "I", "D", "~", "?"]);
  assert.equal(statusBadge("measured").words, "Measured");
  assert.equal(statusBadge("user-confirmed").words, "You confirmed");
  assert.equal(statusBadge("inferred").words, "Estimated");
  assert.equal(statusBadge("designed").words, "Your design");
  assert.equal(checkGlyph("pass"), "✓");
  assert.equal(checkGlyph("warning"), "!");
  assert.equal(checkGlyph("fail"), "✕");
  assert.equal(checkGlyph("unknown"), "?");
  assert.throws(() => statusBadge("probably"), /unknown status/);
  assert.throws(() => checkGlyph("maybe"), /unknown check result/);
});

test("every copy export is a non-empty string or a function returning one", () => {
  for (const [key, value] of Object.entries(copy)) {
    const text = typeof value === "function" ? (value as (s: string) => string)("x") : value;
    assert.equal(typeof text, "string", key);
    assert.ok((text as string).length > 0, key);
  }
});

test("the engine's reason reaches the reader", () => {
  assert.equal(volume(null, "no data under the wall"), "Not known: no data under the wall");
  assert.equal(height2(NaN, "outside the data extent"), "Not known: outside the data extent");
});

test("heights show their sigma, and a missing sigma says so", () => {
  assert.equal(heightSigma(0.6, 0.05), "0.60 ± 0.05 m");
  assert.equal(heightSigma(0.6, null), "0.60 m (± not known)");
  assert.match(heightSigma(null, 0.05), /^Not known/);
});

test("net haul: balanced, away, in, unknown, and an unknown is never pasted into a sentence", () => {
  assert.equal(haulLine(0.03), copy.balanced);
  assert.equal(haulLine(2.34), "About 2.3 m³ of extra soil to truck away.");
  assert.equal(haulLine(-2.34), "About 2.3 m³ of extra soil to bring in.");
  assert.equal(haulLine(null, "the ground has no data"), "Not known: the ground has no data");
});

test("a preview is a ~ on the value; an unknown stays unknown; a bad time is not NaN", () => {
  assert.equal(preview(volume(null)), volume(null));
  assert.equal(preview(chipRange(3.1, 4.1)), "~(3.1–4.1)");
  assert.match(time24(NaN, 0), /^Not known/);
  assert.match(time24(24, 0), /^Not known/);
});

test("badge lookups do not inherit object prototype keys", () => {
  assert.throws(() => statusBadge("constructor"), /unknown status/);
  assert.throws(() => checkGlyph("toString"), /unknown check result/);
});
