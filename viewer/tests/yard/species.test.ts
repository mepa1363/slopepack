// Run with: node --test tests/yard/species.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { SPECIES, ZONES } from "../../src/yard/catalog/species.ts";

test("the starter catalogue has about 40 species with unique ids that can be an op kind", () => {
  assert.ok(SPECIES.length >= 35 && SPECIES.length <= 45, String(SPECIES.length));
  const ids = new Set(SPECIES.map((s) => s.id));
  assert.equal(ids.size, SPECIES.length);
  for (const id of ids) assert.match(id, /^[a-z_]{1,40}$/);
});

test("every record is complete, plausible, hardy to Calgary (4a) and marked default with a source note", () => {
  for (const s of SPECIES) {
    assert.ok(s.common && s.latin && s.form, s.id);
    assert.ok(s.mature_height_m > 0 && s.mature_height_m <= 30, s.id);
    assert.ok(s.mature_spread_m > 0 && s.mature_spread_m <= 20, s.id);
    assert.ok(s.years_to_mature >= 1 && s.years_to_mature <= 60, s.id);
    assert.ok(s.sapling_fraction > 0 && s.sapling_fraction < 1, s.id);
    assert.ok(["full", "part", "shade"].includes(s.sun), s.id);
    assert.ok(ZONES.indexOf(s.zone_min) >= 0 && ZONES.indexOf(s.zone_min) <= ZONES.indexOf("4a"), s.id);
    assert.equal(s.seasonal_colour.length, 12, s.id);
    for (const c of s.seasonal_colour) assert.ok(/^#[0-9a-f]{6}$/.test(c), s.id);
    assert.ok(s.bloom_months.every((m) => Number.isInteger(m) && m >= 1 && m <= 12), s.id);
    assert.equal(s.lod_assets.length, 0, `${s.id}: assets arrive with the M4-06 pipeline`);
    assert.equal(s.source, "default", s.id);
    assert.ok(/^\d{4}-\d{2}-\d{2}$/.test(s.source_date), s.id);
    assert.equal(s.deciduous, !["spruce", "pine", "arbor_vitae"].includes(s.form) && !["mugo_pine", "savin_juniper"].includes(s.id), s.id);
    // Calgary leaf-out is in May: a deciduous plant is not in leaf in April
    if (s.deciduous) assert.equal(s.seasonal_colour[3], s.seasonal_colour[0], `${s.id} April`);
    assert.ok(s.source_note.length > 10, s.id);
  }
});
