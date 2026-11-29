import test from "node:test";
import assert from "node:assert/strict";
import {
  base,
  History,
  makeObject,
  validateObject,
  area,
  suggest,
} from "./engine.js";
for (const name of ["flat", "moderate", "steep"])
  test(
    name + " known dimensions, level, isolation, undo and persistence",
    () => {
      const site = base(name),
        immutable = JSON.stringify(site),
        h = new History(site);
      const o = makeObject(site, "deck", [
          [0, -3],
          [4, -3],
          [4, 0],
          [0, 0],
        ]),
        cmd = { type: "CreateObject", value: o };
      assert.equal(area(o.points), 12);
      h.commit([cmd]);
      const exact = structuredClone(h.state);
      h.undo();
      assert.equal(h.state.objects.length, 0);
      h.redo();
      assert.deepEqual(h.state, exact);
      const alt = h.fork("second");
      alt.commit([
        { type: "UpdateObject", id: o.id, value: { level: o.level + 0.2 } },
      ]);
      assert.deepEqual(h.state, exact);
      assert.deepEqual(
        History.load(site, JSON.parse(JSON.stringify(alt.json()))).state,
        alt.state,
      );
      assert.equal(JSON.stringify(site), immutable);
      assert.throws(() =>
        h.commit([{ type: "DeleteProposedObject", id: "house" }]),
      );
      assert.throws(() =>
        History.load({ ...site, id: "new-terrain" }, h.json()),
      );
      assert.throws(() => History.load(site, { ...h.json(), schema: 99 }));
    },
  );
test("atomic rejection of invalid footprints, occlusion, map stale anchors, baseline writes", () => {
  const site = base(),
    h = new History(site),
    good = makeObject(site, "area", [
      [0, 0],
      [2, 0],
      [2, 2],
      [0, 2],
    ]);
  for (const points of [
    [
      [0, 0],
      [3, 2],
      [0, 2],
      [2, 0],
    ],
    [
      [-11, 2],
      [-3, 2],
      [-3, 9.9],
      [-11, 9.9],
    ],
    [
      [11, 0],
      [13, 0],
      [12, 2],
    ],
  ]) {
    const bad = makeObject(site, "area", points);
    assert.throws(() =>
      h.commit([good, bad].map((value) => ({ type: "CreateObject", value }))),
    );
    assert.equal(h.state.objects.length, 0);
    assert.equal(h.cursor, 0);
  }
  assert.throws(() =>
    validateObject(site, {
      ...good,
      anchor: { surface: "terrain", version: "obsolete" },
    }),
  );
  const unresolved = {
    id: "ink",
    baselineId: site.id,
    samples: [{ screen: [20, 40], time: 1, hit: null }],
  };
  assert.equal(suggest(unresolved), "note");
  assert.throws(() =>
    h.commit([
      { type: "AddStroke", value: unresolved },
      { type: "CreateObject", value: { ...good, strokeId: "ink" } },
    ]),
  );
  assert.equal(h.cursor, 0);
  assert.throws(() =>
    h.commit([{ type: "CreateObject", value: { ...good, id: "house" } }]),
  );
});
test("site and proposal locks remain separate from review and removal suggestions", () => {
  const site = base(),
    h = new History(site),
    o = makeObject(site, "furniture", [[4, 3]], "asset");
  h.commit([
    { type: "CreateObject", value: o },
    { type: "UpdateObject", id: o.id, value: { locked: true } },
  ]);
  assert.throws(() =>
    h.commit([{ type: "MoveObject", id: o.id, value: { points: [[5, 3]] } }]),
  );
  assert.throws(() => h.commit([{ type: "DeleteProposedObject", id: o.id }]));
  h.commit([
    { type: "ReviewFeature", value: "tree canopy" },
    { type: "ProposeExistingRemoval", id: "house" },
  ]);
  assert.deepEqual(site.existing, ["terrain", "house"]);
  assert.equal(h.state.review.status, "reviewed inference");
  assert.equal(h.state.removals[0].status, "proposed");
  const child = h.fork("second");
  child.undo();
  assert.equal(child.state.revision, "second");
});
test("validate typed commands, real surface hits and the undone redo tail on import", () => {
  const site = base(),
    h = new History(site);
  const o = makeObject(site, "deck", [
    [0, 0],
    [2, 0],
    [2, 2],
    [0, 2],
  ]);
  for (const invalid of [
    { material: "unknown" },
    { locked: 0 },
    { level: Infinity },
    { anchor: { ...o.anchor, frame: "screen" } },
  ]) {
    assert.throws(() =>
      h.commit([{ type: "CreateObject", value: { ...o, ...invalid } }]),
    );
  }
  const hit = {
    surface: "terrain",
    version: site.id,
    normal: [0, 0, 1],
    enu: [1, 2, 35],
    triangle: 1592,
    confidence: "synthetic",
  };
  const raw = {
    id: "s",
    baselineId: site.id,
    samples: [{ screen: [100, 50], time: 1, hit }],
  };
  assert.throws(() => h.commit([{ type: "AddStroke", value: raw }]));
  hit.enu = [2, 2, 0.24];
  for (const contradiction of [
    { barycentric: [0, 0, 1] },
    { normal: [0, 0, -1] },
  ]) {
    const bad = structuredClone(raw);
    Object.assign(bad.samples[0].hit, contradiction);
    assert.throws(() => h.commit([{ type: "AddStroke", value: bad }]));
  }
  h.commit([{ type: "AddStroke", value: raw }]);
  h.undo();
  const serialized = structuredClone(h.json());
  serialized.log[0].commands[0].value.samples[0].hit.version = "replaced";
  assert.throws(() => History.load(site, serialized));
  const area = makeObject(site, "area", [
    [1, 1],
    [3, 1],
    [2, 3],
  ]);
  h.commit([
    { type: "CreateObject", value: area },
    { type: "GradeArea", id: area.id, value: 0.8 },
  ]);
  assert.equal(h.state.objects[0].gradeLevel, 0.8);
  assert.equal(h.site.slope, 0.12);
});
