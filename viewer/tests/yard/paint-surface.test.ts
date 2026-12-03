// SURF-paint: the pure parts of the Paint surface, with exact answers. The ground (pick, terrain) is
// swapped in later; nothing here needs it.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Sync, type Transport, type Clock, type ServerDesign, type PostBody } from "../../src/yard/engine/sync.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import { decode } from "../../src/yard/doc/paint.ts";
import { createStore } from "../../src/yard/app/store.ts";
import { reportModel } from "../../src/yard/hud/correction-report-model.ts";
import { strokeVerdict, type DrawPreview } from "../../src/yard/interact/freehand.ts";
import { brushOp, mintId } from "../../src/yard/app/surfaces/paint/brush.ts";
import { USES, useChoices, reportInput, commitUse } from "../../src/yard/app/surfaces/paint/uses.ts";
import { createPreviewClient, activeOption } from "../../src/yard/app/surfaces/paint/preview.ts";
import { groundOf } from "../../src/yard/app/surfaces/paint/ground.ts";

const base = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/ops/paint.json", import.meta.url), "utf8")).base;
const ring: [number, number][] = [[705002, 5659008], [705006, 5659008], [705006, 5659014], [705002, 5659014]];
const report = { headline: "", closed: true, gap_m: 0, kept_raw: false, total_change_m: 0, corrections: [], flags: [] };
const closed = { geometry: { type: "Polygon", coordinates: [[...ring, ring[0]]] }, closed: true, allowed_kinds: ["deck", "fence"], report } as unknown as DrawPreview;
const open = { geometry: { type: "LineString", coordinates: ring }, closed: false, allowed_kinds: ["fence"], report: { ...report, closed: false } } as unknown as DrawPreview;
const plane = (_x: number, y: number) => 0.2 * (y - 5659000);
const clock: Clock = { setTimeout: () => 1, clearTimeout: () => {} };
const storage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };

function make() {
  const posted: PostBody[] = [];
  const transport: Transport = {
    get: async (): Promise<ServerDesign> => ({ revision: 0, base, log: [], cursor: 0 }),
    post: async (b) => { posted.push(b); return { revision: 1, cursor: b.ops.length, engine_values: {} }; },
  };
  const sync = new Sync({ transport, storage, clock, key: "t" });
  return { store: createStore(sync, "medium"), sync, posted };
}
let n = 0;
const env = () => ({ option: "A", at: "2026-12-02", mintId: () => (++n).toString(16).padStart(32, "0"), heightAt: plane });

test("a closed stroke may become a patio or a lawn; an open one nothing yet", () => {
  assert.deepEqual(USES, ["bed", "path", "patio", "lawn", "fence"]);
  assert.deepEqual(useChoices(closed), ["patio", "lawn"]);
  assert.deepEqual(useChoices(open), []);
});

test("the correction report names the uses the surface offers, in the house words", () => {
  assert.equal(reportModel(reportInput(closed)).canBe, "This can be a patio or lawn.");
});

test("a patio is one batch, one undo removes stamp and paint, redo brings both back", async () => {
  const { store, sync, posted } = make();
  await store.load();
  const before = canonicalJson(store.state.doc);
  assert.equal(commitUse(store, closed, "patio", env()), null);
  assert.equal(store.state.doc.stamps.length, 1);
  const paint = store.state.doc.paint as unknown as { classes: string[]; runs: [number, number, number, number][] };
  assert.deepEqual(paint.classes, ["pavers"]);
  assert.equal(decode(paint.runs).size, 2400);
  assert.equal(sync.history.ops.length, 1);
  sync.flush();
  await sync.whenIdle();
  assert.equal(posted[0].ops.length, 1);
  const sent = posted[0].ops[0] as { op: string; ops: unknown[] };
  assert.equal(sent.op, "batch");
  assert.equal(sent.ops.length, 2);
  store.undo();
  assert.equal(canonicalJson(store.state.doc), before);
  store.redo();
  assert.equal(store.state.doc.stamps.length, 1);
});

test("a use the surface cannot build gives words, not a throw, and changes nothing", async () => {
  const { store } = make();
  await store.load();
  const before = canonicalJson(store.state.doc);
  assert.match(commitUse(store, closed, "fence", env()) ?? "", /fence/);
  assert.equal(canonicalJson(store.state.doc), before);
});

test("a lawn disk of 1.0 m paints exactly 316 cells; 0.5 m paints 80", async () => {
  const { store } = make();
  await store.load();
  const at = [705000, 5659000];
  store.dispatch(brushOp([at], 1.0, "lawn", "2026-12-02", env().mintId));
  const p1 = store.state.doc.paint as unknown as { runs: [number, number, number, number][] };
  assert.equal(decode(p1.runs).size, 316);
  store.undo();
  store.dispatch(brushOp([at], 0.5, "lawn", "2026-12-02", env().mintId));
  const p2 = store.state.doc.paint as unknown as { runs: [number, number, number, number][] };
  assert.equal(decode(p2.runs).size, 80);
  assert.equal(p2.runs.length, 10);
});

test("a fresh id is 32 lowercase hex characters", () => {
  assert.match(mintId(), /^[0-9a-f]{32}$/);
});

test("the preview call retries once with the server's revision after a stale one", async () => {
  const calls: { url: string; body: any }[] = [];
  const replies = [
    { ok: false, status: 409, json: async () => ({ code: "stale_revision", current: 7 }) },
    { ok: true, status: 200, json: async () => ({ closed: true }) },
  ];
  const client = createPreviewClient({
    projectId: "p 1", headers: { "X-Studio-Session": "s" },
    fetchImpl: async (url, init) => { calls.push({ url: String(url), body: JSON.parse(String(init?.body)) }); return replies.shift() as unknown as Response; },
  });
  const out = await client.request({ option: "A", stroke: [[1, 2], [3, 4]], cleanup: true });
  assert.deepEqual(out, { closed: true });
  assert.equal(calls.length, 2);
  assert.equal(calls[0].url, "/api/v1/projects/p%201/drawings/preview");
  assert.deepEqual(calls[0].body, { expected_revision: 0, option: "A", stroke: [[1, 2], [3, 4]], cleanup: true });
  assert.equal(calls[1].body.expected_revision, 7);
});

test("a preview error carries the engine's words", async () => {
  const client = createPreviewClient({
    projectId: "p", headers: {},
    fetchImpl: async () => ({ ok: false, status: 422, json: async () => ({ code: "invalid", message: "Check the indicated fields." }) }) as unknown as Response,
  });
  await assert.rejects(client.request({ option: "A", stroke: [], cleanup: true }), /Check the indicated fields\./);
});

test("the active option is A when it exists, else the first", () => {
  assert.equal(activeOption({ A: "x", B: "y" }), "A");
  assert.equal(activeOption({ Z: "x", B: "y" }), "Z");
});

test("a short stroke is refused in words; no ground yet means null", () => {
  assert.equal(strokeVerdict(2, 0), "That stroke was too short. Press, draw the shape and let go.");
  assert.equal(groundOf({} as never), null);
});
