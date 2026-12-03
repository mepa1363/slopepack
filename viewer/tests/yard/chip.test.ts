// M2-07: the TruthChip's text, badge and style, from a quantity. The Solid component only draws this model.
import test from "node:test";
import assert from "node:assert/strict";
import { chipModel } from "../../src/yard/hud/chip-model.ts";

test("a designed volume reads 3.6 m³ (3.1–4.1) with badge D", () => {
  const c = chipModel({ v: 3.6, lo: 3.1, hi: 4.1, status: "designed", unit: "m³" });
  assert.equal(c.text, "3.6 m³ (3.1–4.1)");
  assert.equal(c.badge.letter, "D");
  assert.equal(c.italic, false);
});

test("a preview reads ~3.6 m³ in italics, with the preview badge", () => {
  const c = chipModel({ v: 3.6, lo: 3.1, hi: 4.1, status: "designed", unit: "m³" }, { preview: true });
  assert.equal(c.text, "~3.6 m³");
  assert.equal(c.italic, true);
  assert.equal(c.badge.letter, "~");
});

test("a value with no range says the range is not known, never a bare volume", () => {
  const c = chipModel({ v: 3.6, lo: null, hi: null, status: "designed", unit: "m³" });
  assert.match(c.text, /^3\.6 m³ /);
  assert.notEqual(c.text, "3.6 m³");
});

test("an unknown value shows the reason and the ? badge, never zero", () => {
  const c = chipModel({ v: null, lo: null, hi: null, status: "unknown", unit: "m³", reason: "No ground data here." });
  assert.equal(c.badge.letter, "?");
  assert.ok(c.text.includes("No ground data here."));
  assert.ok(!/\b0\b/.test(c.text));
});

test("a length with sigma uses ± and the measured badge; the popover lists provenance", () => {
  const c = chipModel({ v: 2.4, sigma: 0.15, status: "measured", unit: "m", prov: ["HRDEM 2.0 m, CGVD2013"], method: "lidar" });
  assert.equal(c.text, "2.40 ± 0.15 m");
  assert.equal(c.badge.letter, "M");
  assert.deepEqual(c.popover.map(r => r.label), ["Status", "Source", "Method"]);
});

test("an unrecognised status is an error, not a default badge", () => {
  assert.throws(() => chipModel({ v: 1, status: "guess", unit: "m" } as never));
});

test("badge and popover agree: an unknown value shows ? in both, a preview says Checking…", () => {
  const u = chipModel({ v: null, status: "designed", unit: "m³", reason: "No ground data here." });
  assert.equal(u.badge.letter, "?");
  assert.equal(u.popover[0].value, u.badge.words);
  const p = chipModel({ v: 3.6, lo: 3.1, hi: 4.1, status: "designed", unit: "m³" }, { preview: true });
  assert.equal(p.popover[0].value, p.badge.words);
});

test("a preview with no value is not drawn as a preview: it is unknown, never ~", () => {
  const c = chipModel({ v: null, status: "designed", unit: "m³", reason: "No ground data here." }, { preview: true });
  assert.equal(c.badge.letter, "?");
  assert.equal(c.italic, false);
  assert.ok(!c.text.startsWith("~"));
});

test("a known value cannot carry the status unknown; NaN and undefined are unknown, no range beside them", () => {
  assert.throws(() => chipModel({ v: 3.6, lo: 3.1, hi: 4.1, status: "unknown", unit: "m³" }));
  const c = chipModel({ v: Number.NaN, lo: 3.1, hi: 4.1, status: "designed", unit: "m³", reason: "No ground data here." });
  assert.ok(c.text.includes("No ground data here.") && !c.text.includes("3.1"));
});

test("a height with no sigma says so; it is never a bare height", () => {
  const c = chipModel({ v: 2.4, status: "measured", unit: "m" });
  assert.notEqual(c.text, "2.40 m");
  assert.ok(c.text.startsWith("2.40 m"));
});

test("an area reads whole square metres", () => {
  assert.equal(chipModel({ v: 24.4, status: "designed", unit: "m²" }).text, "24 m²");
});

test("a slope shows its sigma in percent, and an exact length shows none", () => {
  assert.equal(chipModel({ v: 20, sigma: 2.1213, status: "measured", unit: "%" }).text, "20.0 ± 2.1 %");
  assert.equal(chipModel({ v: 10, status: "designed", unit: "m", exact: true }).text, "10.00 m");
});
