// M2-02: every kind of the catalogue and every paint class resolves to a material spec for both
// tiers. Realistic may alias to stylized until M9. Specs are pure data, so this runs in node.
import test from "node:test";
import assert from "node:assert/strict";
import { OBJECT_KINDS, PAINT_CLASSES, SCENE_KINDS, STAMP_KINDS } from "../../src/yard/catalog/kinds.ts";
import { TIERS_OF_MATERIAL, allKinds, getSpec } from "../../src/yard/render/materials/registry.ts";

test("every kind resolves for both tiers", () => {
  const kinds = [...STAMP_KINDS, ...OBJECT_KINDS, ...PAINT_CLASSES, ...SCENE_KINDS];
  assert.ok(kinds.length >= 20);
  for (const tier of TIERS_OF_MATERIAL) {
    for (const kind of kinds) {
      const spec = getSpec(kind, tier);
      assert.ok(spec, `${kind} for ${tier}`);
      assert.match(spec.base, /^#[0-9A-F]{6}$/);
      assert.equal(spec.bands, 3);
    }
  }
});

test("an unknown kind is an error, not a default colour", () => {
  assert.throws(() => getSpec("lava", "stylized"), /no material for kind "lava"/);
});

test("the registry has no kind the catalogue does not list", () => {
  const listed = new Set([...STAMP_KINDS, ...OBJECT_KINDS, ...PAINT_CLASSES, ...SCENE_KINDS]);
  assert.deepEqual(allKinds().filter(k => !listed.has(k)), []);
});

test("the stylized palette matches UI guide 2.2 for the named surfaces", () => {
  const want: Record<string, string> = {
    lawn_level: "#AED487", lawn_gentle: "#97C173", lawn_steep: "#83AD63", patio: "#DCCDB4",
    wall_face: "#D8CFC0", section_face: "#C29470", front_face: "#A97C58", topsoil: "#86603F",
    deck_top: "#C9935F", house_wall_front: "#F3E8D6", roof: "#6F8594", canopy: "#6E9E50",
  };
  for (const [kind, hex] of Object.entries(want)) assert.equal(getSpec(kind, "stylized").base, hex, kind);
});

test("realistic aliases stylized until M9 and says so", () => {
  const spec = getSpec("pavers", "realistic");
  assert.equal(spec.base, getSpec("pavers", "stylized").base);
  assert.equal(spec.aliasOf, "stylized");
  assert.equal(getSpec("pavers", "stylized").aliasOf, undefined);
});
