// Run with: node --test tests/yard/shape.test.ts
// M3-11 pure logic: pad drawing, level snapping, the coalesced level drag, edge toggles, concept brush.
import test from "node:test";
import assert from "node:assert/strict";
import { History } from "../../src/yard/doc/history.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { clickPolygon, easeLevel, LevelDrag, rectRing, snapLevel, toggleEdge } from "../../src/yard/interact/shape.ts";
import { prismCutFill } from "../../src/yard/kernel/cutfill.ts";
import { rasterizeStamps, type BermSpec } from "../../src/yard/kernel/stamps.ts";
import type { Grid } from "../../src/yard/kernel/raster.ts";

const id = (n: number): string => n.toString(16).padStart(32, "0");
const SQUARE = { type: "Polygon", coordinates: [[[705002, 5659022], [705012, 5659022], [705012, 5659030], [705002, 5659030], [705002, 5659022]]] };
const STAMP = id(0xa000);
const add = {
  op: "add", op_id: id(1), origin: "hand", at: "2026-12-02", target: "stamp", id: STAMP, kind: "terrace", option: "A",
  geometry_projected: SQUARE, values: { level_m: { v: 1000, src: "default" } },
};
const ctx = { id: STAMP, at: "2026-12-02", mintId: (() => { let n = 100; return () => id(n++); })() };

test("a rectangle is a counter-clockwise ring of 4 corners whatever the drag direction", () => {
  const want = [[0, 0], [4, 0], [4, 6], [0, 6]];
  assert.deepEqual(rectRing([0, 0], [4, 6]), want);
  assert.deepEqual(rectRing([4, 6], [0, 0]), want);
  assert.deepEqual(rectRing([4, 0], [0, 6]), want);
  assert.throws(() => rectRing([1, 1], [1, 5]), /area/);
});

test("clicked corners close the pad when the last click lands within 0.3 m of the first", () => {
  assert.deepEqual(clickPolygon([[0, 0], [4, 0]]), { ring: [[0, 0], [4, 0]], closed: false });
  const closed = clickPolygon([[0, 0], [4, 0], [4, 6], [0.2, 0.1]]);
  assert.equal(closed.closed, true);
  assert.deepEqual(closed.ring, [[0, 0], [4, 0], [4, 6]]);
  assert.equal(clickPolygon([[0, 0], [4, 0], [0.1, 0.1]]).closed, false, "two corners and a close click is not a pad");
});

test("levels snap to 0.05 m in whole millimetres: 1.074 -> 1.05, 1.075 -> 1.10, -0.026 -> -0.05", () => {
  assert.equal(snapLevel(1.074, 0.05), 1.05);
  assert.equal(snapLevel(1.075, 0.05), 1.1);
  assert.equal(snapLevel(-0.026, 0.05), -0.05);
  assert.equal(snapLevel(1050.123, 0.05), 1050.1);
});

test("30 pointer moves then release is exactly one undo step; undo restores the level", () => {
  const h = new History(emptyDoc());
  h.push(add);
  const drag = new LevelDrag(1000, ctx);
  for (let i = 1; i <= 30; i++) assert.equal(drag.move(1000 + i * 0.0137), snapLevel(1000 + i * 0.0137, 0.05));
  const op = drag.end();
  assert.ok(op);
  h.push(op);
  assert.equal(h.ops.length, 2, "the add plus one update");
  assert.equal(h.doc.stamps[0].params.level_m.value, snapLevel(1000.411, 0.05));
  h.undo();
  assert.equal(h.doc.stamps[0].params.level_m.value, 1000);
});

test("a drag that ends where it began makes no op", () => {
  const drag = new LevelDrag(1000, ctx);
  drag.move(1000.4);
  drag.move(1000.01);
  assert.equal(drag.end(), null);
});

test("edge toggle flips one letter of the per-edge string and leaves the others", () => {
  assert.equal(toggleEdge("wwww", 2), "wwbw");
  assert.equal(toggleEdge("wwbw", 2), "wwww");
  assert.equal(toggleEdge(undefined, 0, 4), "bwww");
  assert.throws(() => toggleEdge("www", 3), /edge/);
});

test("the level eases to its new value over 250 ms; reduced motion jumps", () => {
  assert.equal(easeLevel(1, 2, 0), 1);
  assert.equal(easeLevel(1, 2, 250), 2);
  assert.equal(easeLevel(1, 2, 400), 2);
  const mid = easeLevel(1, 2, 125);
  assert.ok(mid > 1 && mid < 2);
  assert.equal(easeLevel(1, 2, 0, true), 2);
});

test("a brush-only (concept) draft has cut = fill = 0 and says why", () => {
  const g: Grid = { x0: 0, yTop: 5, cell: 1, nx: 5, ny: 5 };
  const existing = new Float64Array(25);
  const brush: BermSpec = { id: "b", line: [[0.5, 2.5], [4.5, 2.5]], height_m: 0.5, width_m: 2, role: "concept" };
  const r = rasterizeStamps(existing, g, [brush]);
  const out = prismCutFill(existing, r.design, r.role, g, r.daylit);
  assert.equal(out.cut, 0);
  assert.equal(out.fill, 0);
  assert.match(out.reason ?? "", /^concept: \d+ cells are concept ground and excluded from checks$/);
  assert.ok(out.conceptCells > 0);
});

import type { StampSpec } from "../../src/yard/kernel/stamps.ts";

test("the windowed rasteriser is identical to the full one (terrace + batter, path, berm, concept, off-grid)", () => {
  const g: Grid = { x0: 0, yTop: 30, cell: 0.5, nx: 60, ny: 60 };
  const existing = new Float32Array(g.nx * g.ny).map((_, i) => 0.2 * (g.yTop - (Math.floor(i / g.nx) + 0.5) * g.cell) + 0.05 * Math.sin(i));
  existing[7] = NaN;
  const specs: StampSpec[] = [
    { id: "a", ring: [[5, 5], [12, 5], [12, 11], [5, 11]], level_m: 3, role: "designed", edges: "wbwb" },
    { id: "b", ring: [[20, 15], [27, 15], [27, 22], [20, 22]], level_m: 1, role: "designed", edges: "bbbb", batter_ratio: 2 },
    { id: "p", line: [[2, 25], [28, 27]], width_m: 1.5, regrade: true, role: "designed" },
    { id: "m", line: [[15, 2], [25, 8]], height_m: 0.4, width_m: 2, role: "designed" },
    { id: "c", line: [[3, 14], [9, 20]], height_m: 0.3, width_m: 2, role: "concept" },
    { id: "far", ring: [[500, 500], [510, 500], [510, 510]], level_m: 1, role: "designed" },
  ];
  const a = rasterizeStamps(existing, g, specs), b = rasterizeStamps(existing, g, specs, { windowed: false });
  assert.deepEqual([...a.design], [...b.design]);
  assert.deepEqual([...a.role], [...b.role]);
  assert.deepEqual([...a.owner], [...b.owner]);
  assert.deepEqual(a.daylit, b.daylit);
});

const same = (specs: StampSpec[], g: Grid, existing: Float32Array): void => {
  const a = rasterizeStamps(existing, g, specs), b = rasterizeStamps(existing, g, specs, { windowed: false });
  assert.deepEqual([...a.design], [...b.design]);
  assert.deepEqual([...a.role], [...b.role]);
  assert.deepEqual([...a.owner], [...b.owner]);
  assert.deepEqual(a.daylit, b.daylit);
};

test("windowed = full where the ground has a ditch or a bank far from the pad (the batter cone reaches the whole grid)", () => {
  const g: Grid = { x0: 0, yTop: 30, cell: 0.5, nx: 60, ny: 60 };
  const pad: StampSpec = { id: "p", ring: [[10, 10], [14, 10], [14, 14], [10, 14]], level_m: 0.5, role: "designed", edges: "bbbb" };
  const ditch = new Float32Array(g.nx * g.ny);
  for (let r = 0; r < g.ny; r++) for (let c = 0; c < g.nx; c++) if (c >= 40 && c <= 41) ditch[r * g.nx + c] = -3;
  same([pad], g, ditch);
  const bank = new Float32Array(g.nx * g.ny);
  for (let r = 0; r < g.ny; r++) for (let c = 52; c < g.nx; c++) bank[r * g.nx + c] = 9;
  same([pad], g, bank);
  assert.equal(rasterizeStamps(bank, g, [pad]).daylit[0], false, "a batter that meets the border is reported, never guessed");
});

test("windowed = full on seeded random ground with steps, NaN holes and a pad partly off the grid", () => {
  const g: Grid = { x0: 0, yTop: 30, cell: 0.5, nx: 60, ny: 60 };
  let seed = 12345;
  const rnd = (): number => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 2 ** 32);
  for (let round = 0; round < 25; round++) {
    const e = new Float32Array(g.nx * g.ny);
    for (let i = 0; i < e.length; i++) e[i] = rnd() < 0.002 ? NaN : Math.floor(rnd() * 3) * rnd() * (round % 2 ? 4 : 0.3);
    const x = rnd() * 36 - 3, y = rnd() * 36 - 3;
    same([{ id: "p", ring: [[x, y], [x + 2 + rnd() * 8, y], [x + 6, y + 2 + rnd() * 8], [x, y + 5]], level_m: rnd() * 2 - 1, role: "designed", edges: "bwbb", batter_ratio: 1 + rnd() * 3 }], g, e);
  }
});

test("snap rejects a step under 1 mm; a double-click adds no corner; a second end() adds no second op; an off-grid start is a no-op grab", () => {
  assert.throws(() => snapLevel(1, 0.0004), /millimetres/);
  assert.deepEqual(clickPolygon([[0, 0], [4, 0], [4, 0], [4, 6]]).ring, [[0, 0], [4, 0], [4, 6]]);
  const d = new LevelDrag(1047.237, ctx);
  d.move(1047.24);
  assert.equal(d.end(), null);
  const e = new LevelDrag(1000, ctx);
  e.move(1001);
  assert.ok(e.end());
  assert.equal(e.end(), null);
});
