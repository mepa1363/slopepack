// M2-02 / M9-01: every kind of the catalogue and every paint class resolves to a material spec for both
// tiers, and the realistic tier is its own PBR spec, never an alias of stylized. Specs are pure data, so
// this runs in node.
import test from "node:test";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { FEATURE_MATERIALS, OBJECT_KINDS, PAINT_CLASSES, SCENE_KINDS, STAMP_KINDS } from "../../src/yard/catalog/kinds.ts";
import { FEATURE_MATERIAL_KIND, SET_REFERENCE, TEXTURE_SETS, TIERS_OF_MATERIAL, allKinds, getSpec, textureRes } from "../../src/yard/render/materials/registry.ts";

test("every kind resolves for both tiers", () => {
  const kinds = [...STAMP_KINDS, ...OBJECT_KINDS, ...PAINT_CLASSES, ...SCENE_KINDS];
  assert.ok(kinds.length >= 20);
  for (const tier of TIERS_OF_MATERIAL) {
    for (const kind of kinds) {
      const spec = getSpec(kind, tier);
      assert.ok(spec, `${kind} for ${tier}`);
      assert.match(spec.base, /^#[0-9A-F]{6}$/);
      if (spec.tier === "stylized") assert.equal(spec.bands, 3);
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
    wall_face: "#D8CFC0", step_tread: "#E4DCCF", step_riser: "#C9BFB0", step_side: "#B9AE9E",
    section_face: "#C29470", front_face: "#A97C58", topsoil: "#86603F", topsoil_side: "#7A573C",
    deck_top: "#C9935F", deck_side: "#9C6A44", deck_board: "#7A5234", timber: "#6B4A33",
    house_wall_front: "#F3E8D6", house_wall_side: "#E8D9C2", roof: "#6F8594", house_opening: "#4F6B7A",
    canopy: "#6E9E50", canopy_highlight: "#8DB86B", hedge: "#5E8C4A", blossom: "#C9A3D6",
  };
  for (const [kind, hex] of Object.entries(want)) assert.equal(getSpec(kind, "stylized").base, hex, kind);
});

test("no realistic spec aliases stylized", () => {
  assert.deepEqual(allKinds().filter(k => "aliasOf" in getSpec(k, "realistic")), []);
  for (const k of allKinds()) assert.equal(getSpec(k, "realistic").tier, "realistic", k);
});

test("realistic texture sets: pavers carry SSR, steep lawn is grass, hatch and opacity are copied from the one source", () => {
  const pavers = getSpec("pavers", "realistic");
  assert.equal(pavers.tier === "realistic" && pavers.maps?.set, "pavers");
  assert.equal(pavers.tier === "realistic" && pavers.ssr, true);
  const lawn = getSpec("lawn_steep", "realistic");
  assert.equal(lawn.tier === "realistic" && lawn.maps?.set, "grass");
  for (const k of allKinds()) {
    assert.equal(getSpec(k, "realistic").hatch, getSpec(k, "stylized").hatch, `${k} hatch`);
    assert.equal(getSpec(k, "realistic").opacity, getSpec(k, "stylized").opacity, `${k} opacity`);
  }
  const house = getSpec("house_wall_front", "realistic");
  assert.equal(house.tier === "realistic" && house.maps, undefined); // untextured PBR is still realistic
});

test("a kind\'s tint is its base over its set\'s reference: slope classes stay distinct", () => {
  const hex = (h: string) => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const tint = (kind: string) => {
    const s = getSpec(kind, "realistic"); const ref = hex(SET_REFERENCE[s.maps!.set]); return hex(s.base).map((v, i) => v / ref[i]);
  };
  assert.deepEqual(tint("lawn_gentle"), [1, 1, 1]);
  assert.notEqual(tint("lawn_steep").join(), "1,1,1");
  assert.notEqual(tint("lawn_level").join(), tint("lawn_steep").join());
  assert.deepEqual(tint("timber").map(v => v < 1), [true, true, true]); // dark timber stays darker than the deck set
});

test("texture resolution by device and quality tier", () => {
  assert.equal(textureRes({ phone: true, tier: "high" }), "1k");
  assert.equal(textureRes({ phone: false, tier: "low" }), "1k");
  assert.equal(textureRes({ phone: false, tier: "medium" }), "2k");
  assert.equal(textureRes({ phone: false, tier: "high" }), "2k");
});

test("every texture set a spec names has colour, normal and ORM files at 1k and 2k in the manifest", () => {
  const manifest = JSON.parse(readFileSync(new URL("../../../assets/manifest.json", import.meta.url), "utf8"));
  const paths = new Set<string>(manifest.assets.map((a: { path: string }) => a.path));
  const used = new Set<string>();
  for (const k of allKinds()) { const s = getSpec(k, "realistic"); if (s.tier === "realistic" && s.maps) used.add(s.maps.set); }
  assert.deepEqual([...used].sort(), [...TEXTURE_SETS].sort());
  for (const set of used) for (const res of ["1k", "2k"]) for (const map of ["color", "normal", "orm"]) {
    assert.ok(paths.has(`textures/realistic/${res}/${set}_${map}.ktx2`), `${set} ${res} ${map}`);
  }
});

test("every draft feature material resolves, and the skirt is not an estimate", () => {
  for (const m of FEATURE_MATERIALS) assert.ok(getSpec(FEATURE_MATERIAL_KIND[m], "stylized"), m);
  const skirt = getSpec("skirt", "stylized");
  assert.equal(skirt.hatch, undefined);
  assert.equal(skirt.opacity, undefined);
});
