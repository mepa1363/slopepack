// Paint raster and the `paint` op (M5-03), TypeScript side. The same fixture runs in tests/yard/test_paint.py.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { applyOp } from "../../src/yard/doc/apply.ts";
import { OpRefused } from "../../src/yard/doc/document.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import { CLASSES, decode } from "../../src/yard/doc/paint.ts";
import { sha256Hex } from "../../src/yard/doc/sha256.ts";

const fixture = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/ops/paint.json", import.meta.url), "utf8"));
const empty = fixture.base;
// The documents are plain JSON; the checks below read their paint field.
type PaintDoc = { paint: { raster_sha256: string; classes: string[]; runs: [number, number, number, number][] } };
const paintOf = (doc: unknown) => (doc as PaintDoc).paint;
function refusalCode(run: () => unknown): string {
  try {
    run();
  } catch (err) {
    if (err instanceof OpRefused) return err.code;
    throw err;
  }
  return "";
}
const stroke = (points: number[][], radius: number, cls = "lawn", n = 1) => ({
  op: "paint", op_id: n.toString(16).padStart(32, "0"), origin: "hand", at: "2026-12-02",
  stroke: { points, radius_m: radius, paint_class: cls },
});

test("a 1.0 m disk at the origin marks exactly the cells whose centres are within 1.0 m", () => {
  // In integers: centre = ((2i+1)/20, (2j+1)/20) m, within 1.0 m when (2i+1)^2 + (2j+1)^2 <= 400.
  const expected = new Set<string>();
  for (let i = -30; i < 30; i++) for (let j = -30; j < 30; j++) if ((2 * i + 1) ** 2 + (2 * j + 1) ** 2 <= 400) expected.add(`${i},${j}`);
  assert.equal(expected.size, 316);
  assert.equal(fixture.disk_cell_count, 316);
  const doc = applyOp(empty, stroke([[0, 0]], 1.0) as never);
  assert.deepEqual(new Set(decode(paintOf(doc).runs).keys()), expected);
  assert.deepEqual(paintOf(doc).classes, ["lawn"]);
});

test("the fixture steps give the same document and the same bytes as Python", () => {
  let doc = empty;
  fixture.steps.forEach((step: { op: unknown; expected: unknown; canonical: string }, n: number) => {
    doc = applyOp(doc, step.op as never);
    assert.equal(canonicalJson(doc), step.canonical, `step ${n + 1}`);
    assert.equal(canonicalJson(doc), canonicalJson(step.expected), `step ${n + 1}`);
  });
});

// Digests from Python's hashlib, across the padding edges (55, 56, 64 bytes) and non-ASCII.
const DIGESTS: Record<string, string> = {"": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "abc": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", "\u00e9": "4a99557e4033c3539de2eb65472017cad5f9557f7a0625a09f1c3f6e2ba69c4c"};
test("sha256 matches hashlib on short texts and on long ones", () => {
  for (const [text, digest] of Object.entries(DIGESTS)) assert.equal(sha256Hex(text), digest);
  const long: Record<number, string> = {"55": "d5e285683cd4efc02d021a5c62014694958901005d6f71e89e0989fac77e4072", "56": "04c26261370ee7541549d16dee320c723e3fd14671e66a099afe0a377c16888e", "64": "7ce100971f64e7001e8fe5a51973ecdfe1ced42befe7ee8d5fd6219506b5393c", "1000": "44f8354494a5ba03ba1792a8d3e9c534c47a9181980fde7a3f44b06ef2ae7c7f"};
  for (const [n, digest] of Object.entries(long)) assert.equal(sha256Hex("x".repeat(Number(n))), digest);
});

test("the hash is the sha256 of the canonical runs and the class list follows the cells", () => {
  const a = applyOp(empty, stroke([[0, 0]], 1.0) as never);
  const b = applyOp(a, stroke([[5, 5]], 0.5, "pavers", 2) as never);
  assert.equal(paintOf(b).raster_sha256, sha256Hex(canonicalJson(paintOf(b).runs)));
  for (const step of fixture.steps) assert.equal(step.expected.paint.raster_sha256, sha256Hex(canonicalJson(step.expected.paint.runs))); // Python wrote these
  assert.notEqual(paintOf(a).raster_sha256, paintOf(b).raster_sha256);
  assert.deepEqual(paintOf(b).classes, ["lawn", "pavers"]);
  const c = applyOp(a, stroke([[0, 0]], 2.0, "gravel", 3) as never);
  assert.deepEqual(paintOf(c).classes, ["gravel"]);
  assert.ok(CLASSES.includes("flagstone"));
});

test("a stroke that marks no cell leaves paint null, and the input document is not changed", () => {
  const before = canonicalJson(empty);
  assert.equal((applyOp(empty, stroke([[0, 0]], 0.01) as never) as unknown as { paint: null }).paint, null);
  assert.equal(canonicalJson(empty), before);
});

test("an unknown class, an oversize stroke and a bad paint in a batch are refused with `invalid`", () => {
  const bad = [
    stroke([[0, 0]], 1.0, "lava"),
    stroke([[0, 0], [400, 400]], 20),
    { op: "batch", op_id: "9".padStart(32, "0"), origin: "hand", at: "2026-12-02", ops: [stroke([[0, 0]], 1.0), stroke([[0, 0]], 1.0, "lava", 3)] },
  ];
  for (const op of bad) {
    assert.equal(refusalCode(() => applyOp(empty, op as never)), "invalid");
  }
});

test("many short segments over the total budget are refused", () => {
  const points = Array.from({ length: 600 }, (_, i) => [i * 0.5, 0]);
  assert.equal(refusalCode(() => applyOp(empty, stroke(points, 20) as never)), "invalid");
});

test("far points and a chat-origin stroke are refused like Python", () => {
  assert.equal(refusalCode(() => applyOp(empty, stroke([[1e17, 0]], 1) as never)), "invalid");
  assert.equal(refusalCode(() => applyOp(empty, stroke([[-1, 0]], 1) as never)), "invalid");
  assert.equal(refusalCode(() => applyOp(empty, { ...stroke([[0, 0]], 1), origin: "chat" } as never)), "ungrounded_number");
});

test("a fill marks the cells inside a ring exactly, and needs three points", () => {
  const ring = [[1, 2], [5, 2], [5, 8], [1, 8]];
  const op = { ...stroke(ring, 0.01, "pavers"), stroke: { points: ring, radius_m: 0.01, paint_class: "pavers", mode: "fill" } };
  const cells = new Set(decode(paintOf(applyOp(empty, op as never)).runs).keys());
  const expected = new Set<string>();
  for (let i = 10; i < 50; i++) for (let j = 20; j < 80; j++) expected.add(`${i},${j}`);
  assert.deepEqual(cells, expected);
  const two = { ...op, stroke: { ...op.stroke, points: ring.slice(0, 2) } };
  assert.equal(refusalCode(() => applyOp(empty, two as never)), "invalid");
});

test("a ring with a huge row-by-edge cost is refused", () => {
  const tall = Array.from({ length: 300 }, (_, k) => [1 + (k % 2) * 0.05, (k * 1000) / 300]);
  const op = { ...stroke(tall, 0.01, "pavers"), stroke: { points: tall, radius_m: 0.01, paint_class: "pavers", mode: "fill" } };
  assert.equal(refusalCode(() => applyOp(empty, op as never)), "invalid");
});
