// APP-02: the starters offer (M6-03 through template ops) applies as one undo step.
import test from "node:test";
import assert from "node:assert/strict";
import { Sync, type Transport, type Clock, type ServerDesign } from "../../src/yard/engine/sync.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { createStore } from "../../src/yard/app/store.ts";
import { applyStarter, fetchOffer, offerUrl, type Starter } from "../../src/yard/app/starters.ts";

const throwsRange = (fn: () => unknown): void => {
  let caught: unknown = null;
  try { fn(); } catch (e) { caught = e; }
  assert.ok(caught instanceof RangeError);
};

const hex = (n: number): string => n.toString(16).padStart(32, "0");
const SQUARE = { type: "Polygon", coordinates: [[[705002, 5659022], [705012, 5659022], [705012, 5659030], [705002, 5659030], [705002, 5659022]]] };
const meta = (n: number) => ({ op_id: hex(n), origin: "template", at: "2026-12-03" });
const STARTER: Starter = {
  key: "patio", title: "Level patio by the house", blurb: "b", reason: null, sha256: "s",
  ops: [
    { op: "set_option", ...meta(1), action: "rename", slot: "A", name: "Level patio by the house" },
    { op: "add", ...meta(2), target: "stamp", id: hex(0x900), kind: "terrace", option: "A", geometry_projected: SQUARE, values: { level_m: { v: 1000, src: "default" } } },
  ],
};
const clock: Clock = { setTimeout: () => 1, clearTimeout: () => {} };
const storage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const transport: Transport = {
  get: async (): Promise<ServerDesign> => ({ revision: 0, base: emptyDoc({ A: "Option A" }), log: [], cursor: 0 }),
  post: async (b) => ({ revision: 1, cursor: b.ops.length, engine_values: {} }),
};

test("the offer URL is the project's starters endpoint for the slot", () => {
  assert.equal(offerUrl("p 1", "B"), "/api/v1/projects/p%201/starters/B");
});

test("fetchOffer returns the server's offer and sends the session header", async () => {
  let seen: { url: string; headers?: Record<string, string> } | null = null;
  const offer = await fetchOffer(async (url, init) => {
    seen = { url, headers: init?.headers };
    return { ok: true, status: 200, json: async () => ({ option: "A", offered: true, label: "L", starters: [STARTER] }) };
  }, "p", "A", { "X-Studio-Session": "s" });
  assert.equal(offer.offered, true);
  assert.deepEqual(seen, { url: "/api/v1/projects/p/starters/A", headers: { "X-Studio-Session": "s" } });
});

test("a starter applies as one batch: one undo step puts the empty option back", async () => {
  const store = createStore(new Sync({ transport, storage, clock, key: "s" }), "medium");
  await store.load();
  applyStarter(store, STARTER, { mint: () => hex(0x777), now: () => "2026-12-03" });
  assert.equal(store.state.doc.options.A, "Level patio by the house");
  assert.equal(store.state.doc.stamps.length, 1);
  assert.equal(store.state.doc.stamps[0].id, hex(0x900));
  store.undo();
  assert.equal(store.state.doc.options.A, "Option A");
  assert.equal(store.state.doc.stamps.length, 0);
});

test("a starter with a reason is refused, not applied", async () => {
  const store = createStore(new Sync({ transport, storage, clock, key: "s" }), "medium");
  await store.load();
  throwsRange(() => applyStarter(store, { ...STARTER, reason: "No room" }, { mint: () => hex(1), now: () => "2026-12-03" }));
  assert.equal(store.state.doc.stamps.length, 0);
});
