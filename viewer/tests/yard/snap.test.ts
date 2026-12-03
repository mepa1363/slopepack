// Run with: node --test tests/yard/snap.test.ts. Snapping and the ghost (M4-02).
import test from "node:test";
import assert from "node:assert/strict";
import { fromFrame, toFrame, snapPoint, GRID_M, EDGE_SNAP_M, type HouseFrame } from "../../src/yard/interact/snap.ts";
import { createGhost, rectRing } from "../../src/yard/interact/ghost.ts";
import { applyOp } from "../../src/yard/doc/apply.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";

// A house frame rotated 20 degrees from ENU (as test_drawing.py's FRAME_HEADING), origin in UTM metres.
// Expected doubles: HouseFrame(origin=(705000, 5659000), heading_deg=20).from_frame((1.25, 2.5)).
const frame: HouseFrame = { origin: [705000, 5659000], headingDeg: 20 };
const near = (a: number, b: number, tol = 1e-9): void => assert.ok(Math.abs(a - b) <= tol, `${a} vs ${b}`);

test("a pointer at frame-local (1.13, 2.38) snaps to (1.25, 2.50); ENU matches the expected doubles to 1e-9", () => {
  const pointer = fromFrame(frame, [1.13, 2.38]);
  const s = snapPoint(pointer, { frame, segments: [], free: false });
  assert.equal(s.by, "grid");
  const local = toFrame(frame, s.point);
  near(local[0], 1.25); near(local[1], 2.5);
  // expected values from src/slopepack/drawing.py HouseFrame.from_frame((1.25, 2.5))
  near(s.point[0], 704998.0782936271); near(s.point[1], 5659002.029666134);
});

test("frame round trip", () => {
  const p = toFrame(frame, fromFrame(frame, [3.3, -1.7]));
  near(p[0], 3.3); near(p[1], -1.7);
});

test("grid and edge distances are the documented ones", () => {
  assert.equal(GRID_M, 0.25);
  assert.equal(EDGE_SNAP_M, 0.3);
});

test("an edge within 0.3 m wins over the grid; a vertex wins over an edge; Alt places freely", () => {
  const seg: [[number, number], [number, number]] = [[0, 0], [10, 0]];
  const e = snapPoint([3.37, 0.2], { frame: null, segments: [seg], free: false });
  assert.equal(e.by, "edge");
  near(e.point[0], 3.37); near(e.point[1], 0);
  const v = snapPoint([0.1, 0.1], { frame: null, segments: [seg], free: false });
  assert.equal(v.by, "vertex");
  assert.deepEqual(v.point, [0, 0]);
  const far = snapPoint([3.37, 0.4], { frame: null, segments: [seg], free: false });
  assert.equal(far.by, "grid");
  const f = snapPoint([3.37, 0.2], { frame: null, segments: [seg], free: true });
  assert.equal(f.by, "free");
  assert.deepEqual(f.point, [3.37, 0.2]);
});

test("R turns the ghost 15 degrees; three presses give 45", () => {
  const g = createGhost({ kind: "deck", frame, segments: [] });
  assert.equal(g.headingDeg(), 20); // starts aligned with the house frame
  g.rotate(); g.rotate(); g.rotate();
  assert.equal(g.headingDeg(), 65);
});

test("a rectangle ring matches objects.build_geometry", () => {
  const ring = rectRing([0, 0], 4, 2, 90);
  // heading 90: the long side runs east; corners (-1,-1),(1,-1),(1,1),(-1,1) of along/across
  near(ring[0][0], -2); near(ring[0][1], 1);
  near(ring[2][0], 2); near(ring[2][1], -1);
});

test("commit gives one valid add op with every default param and src default", () => {
  const g = createGhost({ kind: "deck", frame, segments: [] });
  g.move(fromFrame(frame, [1.13, 2.38]), { alt: false });
  const op = g.commit({ option: "A", at: "2026-12-02", id: "a".repeat(32), opId: "b".repeat(32) });
  assert.equal(op.op, "add");
  assert.equal(op.values.length_m.src, "default");
  const doc = applyOp(emptyDoc(), op);
  assert.equal(doc.objects.length, 1);
});

test("the ghost tint is unknown until a preview result exists, never pass", () => {
  const g = createGhost({ kind: "deck", frame, segments: [] });
  assert.equal(g.status(), "unknown");
  g.setPreview("fail");
  assert.equal(g.status(), "fail");
});

test("a move or a turn clears the preview tint; a placement before any move is refused", () => {
  const g = createGhost({ kind: "deck", frame, segments: [] });
  assert.throws(() => g.commit({ option: "A", at: "2026-12-02", id: "a".repeat(32), opId: "b".repeat(32) }), /Move the pointer/);
  g.move([705010, 5659010], { alt: false });
  g.setPreview("pass");
  g.move([705011, 5659010], { alt: false });
  assert.equal(g.status(), "unknown");
  g.setPreview("pass"); g.rotate();
  assert.equal(g.status(), "unknown");
});
