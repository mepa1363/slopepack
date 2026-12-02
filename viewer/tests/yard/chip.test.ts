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
