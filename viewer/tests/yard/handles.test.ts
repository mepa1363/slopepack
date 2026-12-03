// Run with: node --test tests/yard/handles.test.ts. Handles and the Precise panel model (M4-05).
import test from "node:test";
import assert from "node:assert/strict";
import { Gesture, handlesFor, HEIGHT_STEP_M, RESIZE_STEP_M } from "../../src/yard/interact/handles.ts";
import { preciseRows } from "../../src/yard/hud/precise-model.ts";
import { applyOp } from "../../src/yard/doc/apply.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
/** The engine's rectangle (objects.build_geometry). */
function rectRing(c: [number, number], length: number, width: number, headingDeg: number): [number, number][] {
  const h = headingDeg * Math.PI / 180, a = [Math.sin(h), Math.cos(h)], b = [Math.cos(h), -Math.sin(h)];
  return ([[-1, -1], [1, -1], [1, 1], [-1, 1]] as const).map(([sl, ss]): [number, number] =>
    [c[0] + sl * length / 2 * a[0] + ss * width / 2 * b[0], c[1] + sl * length / 2 * a[1] + ss * width / 2 * b[1]]);
}
import type { Doc } from "../../src/yard/doc/document.ts";
import type { UpdateOp } from "../../src/yard/doc/ops.ts";

const CENTRE: [number, number] = [705002, 5659001.5];
const id = "d".repeat(32), meta = { opId: "e".repeat(32), at: "2026-12-02" };

function withDeck(): Doc {
  const ring = rectRing(CENTRE, 4, 3, 90);
  const doc = emptyDoc();
  doc.objects.push({
    id, kind: "deck", option: "A", heading_deg: 90,
    geometry_projected: { type: "Polygon", coordinates: [[...ring, ring[0]]] },
    params: {
      length_m: { value: 4, source: "default" }, width_m: { value: 3, source: "default" },
      top_m_above_ground: { value: 0.6, source: "default" }, rail: { value: true, source: "default" }, rail_height_m: { value: 0.9, source: "default" },
    },
    status: "designed", provenance: { source: "studio", method: "m", acquired: "2026-12-02", status: "designed", sigma_v_m: 0.1 },
  });
  return doc;
}
const near = (a: number, b: number, tol = 1e-9): void => assert.ok(Math.abs(a - b) <= tol, `${a} vs ${b}`);

test("a 0.37 m edge drag with snapping gives width + 0.25 and exactly one update op", () => {
  const doc = withDeck();
  const o = doc.objects[0];
  const handle = handlesFor(o).find(h => h.type === "edge" && h.param === "width_m")!;
  const g = new Gesture();
  g.begin(o, handle);
  g.move(0.10); g.move(0.20); g.move(0.37);
  const op = g.end(meta) as UpdateOp;
  assert.equal(op.op, "update");
  assert.equal(op.values!.delta_width_m.v, RESIZE_STEP_M);
  assert.equal(op.values!.delta_width_m.src, "user");
  assert.ok(op.geometry_projected);
  assert.equal(g.end(meta), null); // the gesture is over: no second op
  const after = applyOp(doc, op);
  near(after.objects[0].params.width_m.value as number, 3.25);
  // the moved edge sits 3.25 m from its opposite edge
  const r = (after.objects[0].geometry_projected.coordinates as [number, number][][])[0];
  const across = Math.hypot(r[2][0] - r[1][0], r[2][1] - r[1][1]);
  near(across, 3.25);
});

test("a drag that snaps to zero gives no op", () => {
  const o = withDeck().objects[0];
  const g = new Gesture();
  g.begin(o, handlesFor(o).find(h => h.type === "edge")!);
  g.move(0.05);
  assert.equal(g.end(meta), null);
});

test("Alt (free) keeps the raw drag", () => {
  const o = withDeck().objects[0];
  const g = new Gesture();
  g.begin(o, handlesFor(o).find(h => h.type === "edge" && h.param === "length_m")!);
  g.move(0.37, { free: true });
  near((g.end(meta) as UpdateOp).values!.delta_length_m.v as number, 0.37);
});

test("the height arrow steps 0.10 m (0.05 m with Shift) in one op, no geometry", () => {
  const o = withDeck().objects[0];
  const h = handlesFor(o).find(x => x.type === "height")!;
  assert.equal(h.param, "top_m_above_ground");
  const g = new Gesture();
  g.begin(o, h);
  g.move(0.26);
  const op = g.end(meta) as UpdateOp;
  near(op.values!.delta_top_m_above_ground.v as number, 0.3);
  assert.equal(HEIGHT_STEP_M, 0.1);
  assert.equal(op.geometry_projected, undefined);
  g.begin(o, h); g.move(0.26, { fine: true });
  near((g.end(meta) as UpdateOp).values!.delta_top_m_above_ground.v as number, 0.25);
});

test("the rotate ring turns clockwise from where it was grabbed, snapped to 15 degrees", () => {
  const doc = withDeck();
  const o = doc.objects[0];
  const g = new Gesture();
  g.begin(o, handlesFor(o).find(h => h.type === "rotate")!, 10); // grabbed at bearing 10
  g.move(10.4); // a tiny drag does not jump the object
  assert.equal(g.end(meta), null);
  g.begin(o, handlesFor(o).find(h => h.type === "rotate")!, 10);
  g.move(28); // 18 degrees clockwise from the grab: 90 + 18 snaps to 105
  const op = g.end(meta) as UpdateOp;
  assert.equal(op.heading_deg, 105);
  const r = (applyOp(doc, op).objects[0].geometry_projected.coordinates as [number, number][][])[0];
  const want = rectRing(CENTRE, 4, 3, 105);
  want.forEach((p, i) => { near(r[i][0], p[0], 1e-6); near(r[i][1], p[1], 1e-6); });
});

test("edge drag at a heading of 30 degrees moves the dragged side outward along its normal", () => {
  const ring = rectRing(CENTRE, 4, 3, 30);
  const doc = withDeck();
  doc.objects[0].heading_deg = 30;
  doc.objects[0].geometry_projected = { type: "Polygon", coordinates: [[...ring, ring[0]]] };
  const o = doc.objects[0];
  const length = handlesFor(o).find(h => h.type === "edge" && h.param === "length_m")!;
  const g = new Gesture();
  g.begin(o, length);
  g.move(0.5);
  const after = applyOp(doc, g.end(meta) as UpdateOp);
  near(after.objects[0].params.length_m.value as number, 4.5);
  const r = (after.objects[0].geometry_projected.coordinates as [number, number][][])[0];
  near(Math.hypot(r[1][0] - r[0][0], r[1][1] - r[0][1]), 4.5); // the long side grew by the drag
  near(Math.hypot(r[2][0] - r[1][0], r[2][1] - r[1][1]), 3); // the width is unchanged
});

test("a fire pit has a radius handle: diameter + 0.25 scales the ring about its centre", () => {
  const doc = emptyDoc();
  const ring = Array.from({ length: 32 }, (_, i): [number, number] => {
    const a = -(2 * Math.PI * i) / 32; return [CENTRE[0] + 0.5 * Math.cos(a), CENTRE[1] + 0.5 * Math.sin(a)];
  });
  doc.objects.push({
    id, kind: "fire_pit", option: "A", heading_deg: 0, geometry_projected: { type: "Polygon", coordinates: [[...ring, ring[0]]] },
    params: { diameter_m: { value: 1, source: "default" } }, status: "designed",
    provenance: { source: "studio", method: "m", acquired: "2026-12-02", status: "designed", sigma_v_m: null },
  });
  const o = doc.objects[0];
  const g = new Gesture();
  g.begin(o, handlesFor(o).find(h => h.type === "radius")!);
  g.move(0.3);
  const after = applyOp(doc, g.end(meta) as UpdateOp);
  near(after.objects[0].params.diameter_m.value as number, 1.25);
  const r = (after.objects[0].geometry_projected.coordinates as [number, number][][])[0];
  near(Math.hypot(r[0][0] - CENTRE[0], r[0][1] - CENTRE[1]), 0.625, 1e-9);
});

test("Precise rows name engine params, the absolute level and sigma; an unknown stays unknown", () => {
  const o = withDeck().objects[0];
  const rows = preciseRows(o, { floor_level_m: 1003.25, sigma_v_m: 0.1 });
  assert.ok(rows.some(r => r.name === "width_m" && r.value === "3.00 m"));
  assert.ok(rows.some(r => r.name === "floor_level_m" && r.value.startsWith("1003.25")));
  const unk = preciseRows(o, undefined).find(r => r.name === "floor_level_m")!;
  assert.match(unk.value, /^Not known/);
});

test("Precise: a typed number is one user-set update; a size is refused (use the handles)", async () => {
  const { preciseEditOp } = await import("../../src/yard/hud/precise-model.ts");
  const o = withDeck().objects[0];
  const op = preciseEditOp(o, "top_m_above_ground", 0.75, meta);
  assert.deepEqual(op.values, { top_m_above_ground: { v: 0.75, src: "user" } });
  assert.throws(() => preciseEditOp(o, "width_m", 3.5, meta), /handles/);
});
