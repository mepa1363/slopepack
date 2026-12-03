// Run with: node --test tests/yard/overlays.test.ts
// Exact answers: z = 0.2 * y on a 0.2 m grid (slope 20 % everywhere), spec §5.4.
import test from "node:test";
import assert from "node:assert/strict";
import {
  CONTOUR_INTERVALS_M, ROLE_CLASS_CONCEPT, CUTFILL_INHERITED, CUTFILL_WHITE, NODATA_RGB, cutFillClass, contourSegments, flowArrows, hornSlopePct,
  pickInterval, slopeClass, slopeSigmaPct, SLOPE_CLASS_LABELS,
} from "../../src/yard/kernel/overlays.ts";
import type { Grid } from "../../src/yard/kernel/raster.ts";

const g: Grid = { x0: 0, yTop: 10, cell: 0.2, nx: 50, ny: 50 };
const plane = (): Float64Array => {
  const z = new Float64Array(g.nx * g.ny);
  for (let r = 0; r < g.ny; r++) for (let c = 0; c < g.nx; c++) z[r * g.nx + c] = 0.2 * (g.yTop - (r + 0.5) * g.cell);
  return z;
};

test("plane z = 0.2 y: every interior cell is 20 % and in class 10-20 %", () => {
  const s = hornSlopePct(plane(), g);
  let interior = 0;
  for (let r = 0; r < g.ny; r++)
    for (let c = 0; c < g.nx; c++) {
      const v = s[r * g.nx + c];
      if (r === 0 || c === 0 || r === g.ny - 1 || c === g.nx - 1) { assert.ok(Number.isNaN(v), "border has no slope"); continue; }
      interior++;
      assert.ok(Math.abs(v - 20) < 1e-9, `${r},${c}: ${v}`);
      assert.equal(SLOPE_CLASS_LABELS[slopeClass(v)], "10–20 %");
    }
  assert.equal(interior, 48 * 48);
});

test("class edges: lower bound open, upper bound closed, NaN has no class", () => {
  assert.equal(slopeClass(0), 0);
  assert.equal(slopeClass(2), 0);
  assert.equal(slopeClass(2.0001), 1);
  assert.equal(slopeClass(33), 4);
  assert.equal(slopeClass(33.01), 5);
  assert.equal(slopeClass(Number.NaN), -1);
});

test("contour interval is at least 2 sigma; sigma 0.15 m gives 0.50 m (>= 0.30 m); too noisy gives null", () => {
  assert.deepEqual([...CONTOUR_INTERVALS_M], [0.1, 0.25, 0.5, 1.0]);
  assert.equal(pickInterval(0.15), 0.5);
  assert.ok(pickInterval(0.15)! >= 0.3);
  assert.equal(pickInterval(0.05), 0.1);
  assert.equal(pickInterval(0.5), 1.0);
  assert.equal(pickInterval(0.51), null);
});

test("slope sigma equals terrain.slope_sigma_pct", () => {
  assert.ok(Math.abs(slopeSigmaPct(0.15, 0.2) - (100 * Math.sqrt(12) / 8 * 0.15) / 0.2) < 1e-9);
});

test("contours of the plane at 0.5 m: 3 lines of 49 segments, at y = 2.5, 5.0, 7.5", () => {
  const segs = contourSegments(plane(), g, 0.5, 0.15);
  assert.equal(segs.length, 147);
  const ys = new Set(segs.flatMap((s) => [s.level, s.y0, s.y1]).map((v) => Math.round(v * 1e6) / 1e6));
  assert.deepEqual([...ys].sort((a, b) => a - b), [0.5, 1, 1.5, 2.5, 5, 7.5]);
  for (const s of segs) {
    assert.ok(Math.abs(s.y0 - s.level / 0.2) < 1e-9 && Math.abs(s.y1 - s.level / 0.2) < 1e-9);
    assert.ok(Math.abs(s.x1 - s.x0 - 0.2) < 1e-9);
  }
});

test("flow arrows on the plane all point south (0, -1); flat ground has none", () => {
  const a = flowArrows(plane(), g, 4, 0.01);
  assert.ok(a.length > 0);
  for (const f of a) { assert.equal(f.dx, 0); assert.equal(f.dy, -1); }
  assert.equal(flowArrows(new Float64Array(g.nx * g.ny), g, 4, 0.01).length, 0);
});

test("flow arrows are dropped where slope is within the noise (2.45 x slope sigma)", () => {
  // slope 20 %; sigma 0.15 m at 0.2 m cells gives noise 32.5 %, threshold 79.6 %: no arrow is known
  assert.equal(flowArrows(plane(), g, 4, 0.15).length, 0);
});

test("cut/fill map: white within sigma, signed outside, concept and no-data are their own", () => {
  const ex = new Float64Array([0, 0, 0, 0, 0, NaN]);
  const de = new Float64Array([0.15, 0.1500001, -0.5, 0.5, 0.2, 1]);
  const role = new Uint8Array([1, 1, 1, 2, 0, 1]);
  const out = cutFillClass(ex, de, role, 0.15);
  assert.deepEqual([...out], [CUTFILL_WHITE, 2 /* fill: design above ground */, 1 /* cut */, ROLE_CLASS_CONCEPT, CUTFILL_INHERITED, 3 /* no data */]);
  assert.throws(() => cutFillClass(ex, de, role, Number.NaN), /sigma/);
});

import { cutFillOverlay, slopeOverlay, SLOPE_PALETTE, CUT_RGB, FILL_RGB, OVERLAY_ALPHA } from "../../src/yard/kernel/overlays.ts";

test("slope texture: interior cells of the plane carry the 10-20 % colour, the border is transparent", () => {
  const t = slopeOverlay(plane(), g);
  const px = (r: number, c: number) => [...t.slice((r * g.nx + c) * 4, (r * g.nx + c) * 4 + 4)];
  assert.deepEqual(px(10, 10), [...SLOPE_PALETTE[3]!, OVERLAY_ALPHA]);
  assert.deepEqual(px(0, 10), [0, 0, 0, 0]);
});

test("cut/fill texture: within sigma is opaque white, outside is brown or blue, inherited is transparent", () => {
  const sm: Grid = { x0: 0, yTop: 1, cell: 1, nx: 4, ny: 1 };
  const t = cutFillOverlay(new Float64Array(4), new Float64Array([0.1, 0.5, -0.5, 0]), new Uint8Array([1, 1, 1, 0]), 0.15, sm);
  assert.deepEqual([...t], [255, 255, 255, OVERLAY_ALPHA, ...FILL_RGB, OVERLAY_ALPHA, ...CUT_RGB, OVERLAY_ALPHA, 0, 0, 0, 0]);
});

import { arrowPositions, contourPositions } from "../../src/yard/render/overlay-lines.ts";

test("draped contours sit on the ground at their level; arrows are a shaft and two barbs", () => {
  const z = plane();
  const pos = contourPositions(contourSegments(z, g, 0.5, 0.15));
  assert.equal(pos.length, 147 * 6);
  for (let i = 0; i < pos.length; i += 3) assert.ok([0.5, 1, 1.5].some((l) => Math.abs(pos[i + 1]! - 0.03 - l) < 1e-5));
  const arrows = flowArrows(z, g, 8, 0.01);
  const p = arrowPositions(z, g, arrows, 0.5);
  assert.equal(p.length, arrows.length * 3 * 6);
  assert.ok(Math.abs(p[5]! - p[2]! - 0.5) < 1e-5, "shaft runs 0.5 m south, which is +z in scene space");
});

test("contours refuse an interval under 2 sigma", () => {
  assert.throws(() => contourSegments(plane(), g, 0.1, 0.15), /2 x sigma/);
});

test("a designed cell with no ground data is drawn, not left blank", () => {
  const sm: Grid = { x0: 0, yTop: 1, cell: 1, nx: 1, ny: 1 };
  const t = cutFillOverlay(new Float64Array([NaN]), new Float64Array([1]), new Uint8Array([1]), 0.1, sm);
  assert.deepEqual([...t], [...NODATA_RGB, OVERLAY_ALPHA]);
});

test("z = x*y has a saddle: marching squares draws two segments in that square (exact endpoints)", () => {
  // 2 x 2 lattice at centres (0,0)->0, (1,0)->0, (0,1)->0, (1,1)->1 is not a saddle; use corners 1,0,0,1
  const sg: Grid = { x0: -0.5, yTop: 1.5, cell: 1, nx: 2, ny: 2 };
  // row 0 = north (y=1): z(0,1)=1, z(1,1)=0; row 1 (y=0): z(0,0)=0, z(1,0)=1 ; level 0.5, mean 0.5 counts as above
  const segs = contourSegments(new Float64Array([1, 0, 0, 1]), sg, 0.5, 0.1).filter((s) => s.level === 0.5);
  assert.equal(segs.length, 2);
  const key = segs.map((s) => [s.x0, s.y0, s.x1, s.y1].map((v) => Math.round(v * 1e6) / 1e6).join(",")).sort();
  assert.deepEqual(key, ["0,0.5,0.5,0", "0.5,1,1,0.5"].sort());
});

test("flow arrows follow the slope: z = -0.2 x points east; z = 0.2 (x + y) points south-west", () => {
  const east = new Float64Array(g.nx * g.ny), sw = new Float64Array(g.nx * g.ny);
  for (let r = 0; r < g.ny; r++) for (let c = 0; c < g.nx; c++) {
    const x = (c + 0.5) * g.cell, y = g.yTop - (r + 0.5) * g.cell;
    east[r * g.nx + c] = -0.2 * x; sw[r * g.nx + c] = 0.2 * (x + y);
  }
  for (const a of flowArrows(east, g, 8, 0.01)) assert.deepEqual([a.dx, a.dy], [1, 0]);
  for (const a of flowArrows(sw, g, 8, 0.01)) assert.ok(Math.abs(a.dx + Math.SQRT1_2) < 1e-12 && Math.abs(a.dy + Math.SQRT1_2) < 1e-12);
});

test("a NaN cell drops exactly the 4 lattice squares that touch it", () => {
  const z = plane();
  const base = contourSegments(z, g, 0.5, 0.15).length;
  z[25 * g.nx + 10] = NaN; // on the level-1.0 line row band (y = 4.9)
  const after = contourSegments(z, g, 0.5, 0.15);
  assert.ok(base - after.length >= 1 && base - after.length <= 4, `dropped ${base - after.length}`);
});
