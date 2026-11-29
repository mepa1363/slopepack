import test from "node:test";
import assert from "node:assert/strict";
import { advance, support, accessTreads } from "./walk.js";
import observations from "../../rd-v3/reconstruction/observations.json" with { type: "json" };
import benchmark from "../../rd-v3/benchmark.json" with { type: "json" };
for (const [name, { site, revision }] of Object.entries(benchmark.sites)) {
  const { objects } = revision;
  const deck = objects[0];
  const start = (e, n) => ({ e, n, ...support(site, objects, [e, n]) });
  test(
    name +
      " walls, trunks, furniture, parcel and unknown support stop movement",
    () => {
      for (const [position, delta, obstacle, unknown] of [
        [start(-3, 5), [-5, 0], "House"],
        [start(-6, -5), [0, -4], "Study wall"],
        [start(8, 3), [0, 5], "Tree trunk"],
        [start(6, 0), [0, 3], "Bench"],
        [start(-11, -9), [-3, 0], "Site boundary"],
        [
          start(8, -7),
          [4, 0],
          "Unknown ground support",
          observations.sites[name].support,
        ],
      ]) {
        const final = advance(site, objects, position, delta, unknown);
        assert.equal(final.blocked, obstacle);
        assert.equal(
          support(site, objects, [final.e, final.n], unknown).blocked,
          undefined,
        );
      }
    },
  );
  test(
    name +
      " approved treads support a walk up and down; adjacent ledge rejects",
    () => {
      const treads = accessTreads(site, deck);
      const from = start(2, -8);
      const path = [...objects, ...treads];
      const up = advance(site, path, from, [0, 6]);
      assert.equal(up.surface, deck.id);
      assert.equal(up.z, deck.level);
      assert.equal(advance(site, path, up, [0, -6]).surface, "terrain");
      assert.equal(
        advance(site, path, start(1, -5), [0, 4]).blocked,
        "Ledge · approach by steps",
      );
      const onPath = advance(site, objects, start(5, -2), [1, 0]);
      assert.equal(onPath.surface, "path-1");
    },
  );
}
test("deck moves carry reviewed access in a single reversible command batch", async () => {
  const { maintainAccess } = await import("./walk.js");
  const { site, revision } = benchmark.sites.moderate;
  const deck = revision.objects[0];
  const treads = accessTreads(site, deck);
  const input = structuredClone([...revision.objects, ...treads]);
  const moved = deck.points.map(([e, n]) => [e, n + 1]);
  const batch = maintainAccess(site, input, [
    { type: "MoveObject", id: deck.id, value: { points: moved } },
  ]);
  assert.equal(
    batch.filter((c) => c.type === "DeleteProposedObject").length,
    treads.length,
  );
  const newSteps = batch
    .filter((c) => c.type === "CreateObject")
    .map((c) => c.value);
  assert.deepEqual(newSteps, accessTreads(site, { ...deck, points: moved }));
  assert.deepEqual(input, [...revision.objects, ...treads]);
});
test("the same observed coverage gate protects new commands, restored histories, fork and walk", async () => {
  const { History, base, makeObject } = await import("./engine.js");
  const { checkObservedFootprint } = await import("./coverage.js");
  const site = base("moderate"),
    coverage = observations.sites.moderate.support;
  const check = (o) => checkObservedFootprint(o, coverage);
  const hist = new History(site, [], 0, check);
  const fixtures = [
    makeObject(site, "furniture", [[8.75, -7]]),
    makeObject(site, "furniture", [[9.85, -8.4]]),
    makeObject(site, "path", [
      [7.5, -5.2],
      [11, -5.2],
    ]),
    makeObject(site, "area", [
      [8.2, -8.9],
      [11.8, -8.9],
      [11.8, -5.2],
      [8.2, -5.2],
    ]),
    makeObject(site, "deck", [
      [11.98, 0],
      [12, 0],
      [12, 4],
      [11.98, 4],
    ]),
  ];
  for (const item of fixtures) {
    const cmd = [{ type: "CreateObject", value: item }];
    assert.throws(() => hist.commit(cmd), /observed ground/);
    assert.throws(() => hist.fork("variant").commit(cmd), /observed ground/);
    const legacy = new History(site);
    legacy.commit(cmd);
    assert.throws(
      () => History.load(site, legacy.json(), check),
      /observed ground/,
    );
    legacy.undo();
    assert.throws(
      () => History.load(site, legacy.json(), check),
      /observed ground/,
    );
  }
  const control = benchmark.sites.moderate;
  for (const p of [
    [8.75, -7],
    [9.85, -8.4],
    [-11.78, 0],
  ])
    assert.equal(
      support(control.site, control.revision.objects, p, coverage).blocked,
      "Unknown ground support",
    );
});
