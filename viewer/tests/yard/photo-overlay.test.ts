// M7-03: the photo overlay's paths and pill from a pose response (ADR 0026).
import test from "node:test";
import assert from "node:assert/strict";
import { overlayModel, pathData, type PoseResponse } from "../../src/yard/hud/photo-overlay.ts";

const inferred = (lines: PoseResponse["lines"]): PoseResponse => ({
  status: "inferred",
  reason: null,
  label: "illustrative",
  lines,
});

test("a line becomes one path and the overlay carries the illustrative pill", () => {
  const m = overlayModel(
    inferred([{ id: "deck", kind: "object", points: [[10, 20.04], [30.25, 40], [50, 60]] }]),
  );
  assert.equal(m.status, "inferred");
  assert.equal(m.pill, "Illustrative");
  assert.deepEqual(m.paths, [{ id: "deck", kind: "object", d: "M10 20 L30.3 40 L50 60" }]);
});

test("a line split behind the camera stays two paths with the same id", () => {
  const m = overlayModel(
    inferred([
      { id: "fence", kind: "object", points: [[0, 0], [5, 5]] },
      { id: "fence", kind: "object", points: [[8, 8], [9, 9]] },
    ]),
  );
  assert.equal(m.paths.length, 2);
  assert.deepEqual(m.paths.map((p) => p.id), ["fence", "fence"]);
});

test("a line of fewer than two points, or with a non-finite point, draws nothing", () => {
  assert.equal(pathData([[1, 2]]), null);
  assert.equal(pathData([[1, 2], [Number.NaN, 3]]), null);
  assert.equal(overlayModel(inferred([{ id: "x", kind: "stamp", points: [[1, 2]] }])).paths.length, 0);
});

test("an unknown pose shows the reason and draws nothing, even if lines are present", () => {
  const m = overlayModel({
    status: "unknown",
    reason: "at least 5 point pairs are needed (4 to fit, 1 held out); 4 given",
    label: "illustrative",
    lines: [{ id: "deck", kind: "object", points: [[0, 0], [1, 1]] }],
  });
  assert.equal(m.status, "unknown");
  assert.deepEqual(m.paths, []);
  assert.equal(m.pill, null);
  assert.equal(m.status === "unknown" && m.reason.startsWith("at least 5 point pairs"), true);
});

test("an unknown pose with no reason still says why nothing is drawn", () => {
  const m = overlayModel({ status: "unknown", reason: null, label: "illustrative", lines: [] });
  assert.ok(m.status === "unknown" && m.reason.length > 0);
});

test("an inferred overlay without the illustrative label is refused", () => {
  const bad = { ...inferred([]), label: "measured" } as unknown as PoseResponse;
  assert.throws(() => overlayModel(bad), /illustrative/);
});
