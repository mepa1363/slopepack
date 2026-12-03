// M6-02: the Compare table shows the engine's numbers, by reference, and computes none (spec §7.1).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import type { ChecksDoc } from "../../src/pack.ts";
import { compareRows } from "../../src/yard/hud/compare-model.ts";
import * as copy from "../../src/yard/hud/copy.ts";

const checks = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/compare/checks.json", import.meta.url), "utf8")) as ChecksDoc;
const A = checks.options[0]!;
const B = checks.options[1]!;
const rows = compareRows(checks, ["A", "B"]);
const row = (key: string) => rows.find((r) => r.key === key)!;

test("every engine row holds the very quantity objects of checks.json, summary included", () => {
  assert.equal(row("soil").cells[0]!.quantities[0], A.summary!.soil_to_add_m3);
  assert.equal(row("soil").cells[1]!.quantities[0], B.summary!.soil_to_add_m3);
  assert.equal(row("usable").cells[0]!.quantities[0], A.summary!.usable_area_m2);
  assert.deepEqual(row("checks").cells[0]!.quantities, [A.summary!.checks.passed, A.summary!.checks.failed, A.summary!.checks.unknown]);
  assert.equal(row("cut").cells[1]!.quantities[0], B.cut_m3);
  assert.equal(row("fill").cells[0]!.quantities[0], A.fill_m3);
  assert.equal(row("wallLength").cells[0]!.quantities[0], A.summary!.wall_length_m);
  assert.equal(row("wallHeight").cells[0]!.quantities[0], A.summary!.wall_max_height_m);
});

test("the text shows the engine's numbers and ranges, exactly as the formatters write them", () => {
  assert.equal(row("soil").cells[0]!.text, "31.5 m³ likely 29.5 to 34.5 m³");
  assert.equal(row("usable").cells[1]!.text, "90 m²");
  assert.equal(row("checks").cells[0]!.text, "3 pass, 0 fail, 1 unknown");
  assert.equal(row("wallLength").cells[0]!.text, "15.0 m");
  assert.equal(row("wallLength").cells[1]!.text, "0.0 m");
});

test("wall face area and steps are not computed by the engine: unknown with the reason, never zero", () => {
  for (const key of ["wallFace", "steps"]) {
    for (const cell of row(key).cells) {
      assert.deepEqual(cell.quantities, []);
      assert.equal(cell.badge.letter, "?");
      assert.ok(!/\b0\b/.test(cell.text));
    }
  }
  assert.ok(row("wallFace").cells[0]!.text.includes(copy.wallFaceNotComputed));
  assert.ok(row("steps").cells[0]!.text.includes(copy.stepsNotChecked));
});

test("an option whose pack has no summary yet is unknown with a reason, not a number", () => {
  const old = structuredClone(checks);
  delete old.options[0]!.summary;
  const cell = compareRows(old, ["A"]).find((r) => r.key === "soil")!.cells[0]!;
  assert.equal(cell.badge.letter, "?");
  assert.ok(cell.text.includes(copy.compareRunChecks));
  assert.deepEqual(cell.quantities, []);
});

test("the rows come in spec order and a missing option is refused", () => {
  assert.deepEqual(rows.map((r) => r.key), ["soil", "usable", "checks", "cut", "fill", "wallLength", "wallHeight", "wallFace", "steps"]);
  assert.throws(() => compareRows(checks, ["A", "C"]), /Option C/);
});

test("an option with no walls shows an exact zero tallest wall, not an uncertain one", () => {
  assert.equal(row("wallHeight").cells[1]!.text, "0.00 ± 0.00 m");
});
