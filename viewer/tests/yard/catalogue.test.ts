// Run with: node --test tests/yard/catalogue.test.ts. The catalogue drawer's model (M4-01).
import test from "node:test";
import assert from "node:assert/strict";
import { catalogue } from "../../src/yard/catalog/items.ts";
import { VERB_ORDER, verbForKey, verbForEvent, isTypingTarget } from "../../src/yard/hud/keys.ts";
import { OBJECT_KINDS, PAINT_CLASSES } from "../../src/yard/catalog/kinds.ts";
import { SPECIES } from "../../src/yard/catalog/species.ts";
import { THUMBS } from "../../src/yard/catalog/thumbs.generated.ts";
import { thumbPaths } from "../../src/yard/catalog/thumbs.ts";

test("keys 1 to 6 pick the six verbs in rail order; other keys and typing targets pick nothing", () => {
  assert.deepEqual(VERB_ORDER, ["shape", "build", "plant", "paint", "light", "compare"]);
  assert.deepEqual(["1", "2", "3", "4", "5", "6"].map(verbForKey), VERB_ORDER);
  assert.equal(verbForEvent({ key: "2" }), "build");
  assert.equal(verbForEvent({ key: "2", altKey: true }), null);
  assert.equal(verbForEvent({ key: "2", metaKey: true }), null);
  assert.equal(verbForEvent({ key: "2", repeat: true }), null);
  assert.equal(verbForKey("7"), null);
  assert.equal(verbForKey("a"), null);
  assert.equal(isTypingTarget({ tagName: "INPUT" }), true);
  assert.equal(isTypingTarget({ tagName: "SELECT" }), true);
  assert.equal(isTypingTarget({ tagName: "DIV", isContentEditable: true }), true);
  assert.equal(isTypingTarget({ tagName: "BUTTON" }), false);
  assert.equal(isTypingTarget(null), false);
});

test("Build lists every object kind except planting; Plant starts with the bed then the 41 species", () => {
  const build = catalogue("build");
  assert.deepEqual(build.map(i => i.kind), OBJECT_KINDS.filter(k => k !== "planting"));
  const plant = catalogue("plant");
  assert.equal(plant[0].kind, "planting");
  assert.equal(plant.length, 1 + SPECIES.length);
  assert.equal(plant.length, 42);
  assert.deepEqual(catalogue("paint").map(i => i.kind), PAINT_CLASSES);
  assert.deepEqual(catalogue("shape").map(i => i.kind), ["terrace"]);
});

test("every item has a name, a size or a note, a unique id and, for objects, a thumbnail", () => {
  const all = (["shape", "build", "plant", "paint", "light", "compare"] as const).flatMap(v => catalogue(v));
  assert.equal(new Set(all.map(i => i.id)).size, all.length);
  for (const i of all) {
    assert.ok(i.name.trim().length > 0, `${i.id} has no name`);
    assert.ok(i.detail.trim().length > 0, `${i.id} has no detail`);
    assert.ok(!/_/.test(i.name), `${i.id}: engine name shown to the user`);
  }
  for (const i of catalogue("build")) assert.ok(THUMBS[i.kind]?.length, `${i.kind} has a thumbnail`);
});

test("a plant item carries its years and sun need and says it is a default; every item is from the defaults", () => {
  const elm = catalogue("plant").find(i => i.kind === "brandon_elm")!;
  assert.match(elm.detail, /about 15\.0 m tall/);
  assert.match(elm.detail, /30 years/);
  assert.match(elm.detail, /full sun/);
  for (const i of catalogue("build")) assert.equal(i.source, "default");
});

test("the committed thumbnails are exactly what the generator makes (npm run gen:thumbs)", () => {
  assert.deepEqual(THUMBS, thumbPaths());
});
