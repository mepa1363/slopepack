import test from "node:test";
import assert from "node:assert/strict";
import { groundSupport, readPoints } from "./property-support.js";
const rect = (x, y, w, h) => [
  [x, y],
  [x + w, y],
  [x + w, y + h],
  [x, y + h],
];
const pack = {
  layers: { footprints: [], parcel: { polygons: [[rect(0, 0, 5, 5)]] } },
};
const ground = {
  width: 6,
  height: 6,
  x0: 0,
  y0: 5,
  cell: 1,
  status: Array(36).fill(1),
  z: Array(36).fill(1),
};
test("full-footprint upper bound includes interior grid high point", () => {
  const t = structuredClone(ground);
  t.z[14] = 5;
  assert.deepEqual(groundSupport(rect(0.5, 0.5, 3, 3), pack, t), {
    area: 9,
    highest: 5,
  });
  t.status[14] = 2;
  assert.throws(
    () => groundSupport(rect(0.5, 0.5, 3, 3), pack, t),
    /inferred terrain/,
  );
});
test("withhold outside parcel, self-crossing and protected footprint", () => {
  assert.throws(
    () => groundSupport(rect(-1, -1, 2, 2), pack, ground),
    /parcel/,
  );
  assert.throws(
    () =>
      groundSupport(
        [
          [1, 1],
          [3, 3],
          [3, 1],
          [1, 2],
        ],
        pack,
        ground,
      ),
    /crosses/,
  );
  const protectedSite = {
    ...pack,
    keep: [{ polygons: [[rect(1, 1, 0.5, 0.5)]] }],
  };
  assert.throws(
    () => groundSupport(rect(0.5, 0.5, 2, 2), protectedSite, ground),
    /protected/,
  );
});
test("only finite projected coordinates in the declared frame are accepted", () => {
  const origin = { e: 1, n: 2, h: 3, crs: "test grid", vdatum: "test height" };
  const draft = {
    version: 1,
    kind: "deck-footprint",
    origin,
    crs: origin.crs,
    vertical_datum: origin.vdatum,
    corners_en_m: [[2, 3]],
  };
  assert.deepEqual(readPoints(draft, origin), [[1, 1]]);
  assert.throws(
    () => readPoints({ ...draft, vertical_datum: "different" }, origin),
    /frame/,
  );
  assert.throws(
    () => readPoints({ ...draft, corners_en_m: [["2", 3]] }, origin),
    /corner/,
  );
});
test("positive-area quads at the east and south extent remain supported", () => {
  for (const p of [rect(4, 1, 1, 1), rect(1, 0, 1, 1)])
    assert.deepEqual(groundSupport(p, pack, ground), { area: 1, highest: 1 });
  const largeParcel = {
    layers: { footprints: [], parcel: { polygons: [[rect(-1, -1, 7, 7)]] } },
  };
  for (const p of [rect(4, 1, 1.001, 1), rect(1, -0.001, 1, 1)])
    assert.throws(
      () => groundSupport(p, largeParcel, ground),
      /terrain coverage/,
    );
});
