// SURF-compare: chat accept/reject and the history scrub, through a real store over a fake transport.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Sync, type Transport, type Clock } from "../../src/yard/engine/sync.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import type { Doc } from "../../src/yard/doc/document.ts";
import { createStore } from "../../src/yard/app/store.ts";
import { stateFor } from "../../src/yard/app/surfaces/compare/compare-state.ts";

const read = (p: string) => JSON.parse(readFileSync(new URL(`../../../tests/fixtures/${p}`, import.meta.url), "utf8"));
const BEFORE = read("yard/chat/before.json") as Doc;
const BATCH = read("chat/ops/widen_feet.json");
const DECK = "d".repeat(32);
const proposal = () => ({ outcome: "proposed" as const, text: "I changed Deck 1.", batch: structuredClone(BATCH), objects: [DECK] });
const clock: Clock = { setTimeout: () => 1, clearTimeout: () => {} };
const storage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const transport = (): Transport => ({
  get: async () => ({ revision: 0, base: structuredClone(BEFORE), log: [], cursor: 0 }),
  post: async (b) => ({ revision: 1, cursor: b.ops.length, engine_values: {} }),
});
const make = async () => {
  const s = createStore(new Sync({ transport: transport(), storage, clock, key: "t" }), "medium");
  await s.load();
  return s;
};
const hex = (n: number) => n.toString(16).padStart(32, "0");
const plant = (n: number) => ({
  op: "set_option", op_id: hex(n), origin: "hand", at: "2026-12-02", action: "rename", slot: "A", name: `Deck ${n}`,
});

test("one state per store", async () => {
  const a = await make(), b = await make();
  assert.equal(stateFor(a), stateFor(a));
  assert.notEqual(stateFor(a), stateFor(b));
});

test("a proposal shows a ghost that changes the deck only; the document is untouched", async () => {
  const s = await make();
  const st = stateFor(s);
  st.propose(proposal());
  const g = st.ghost()!;
  assert.deepEqual([g.added, g.changed, g.removed], [[], [DECK], []]);
  assert.equal(s.sync.history.ops.length, 0);
});

test("accept adds exactly one chat batch and the document becomes the ghost", async () => {
  const s = await make();
  const st = stateFor(s);
  st.propose(proposal());
  const ghost = st.ghost()!;
  st.accept();
  const ops = s.sync.history.ops;
  assert.equal(ops.length, 1);
  assert.deepEqual(ops[0], BATCH);
  assert.equal((ops[0] as { origin: string }).origin, "chat");
  assert.equal(canonicalJson(s.state.doc), canonicalJson(ghost.doc));
  assert.equal(st.ghost(), null);
  s.undo(); // one undo step
  assert.equal(canonicalJson(s.state.doc), canonicalJson(BEFORE));
});

test("reject and leave add nothing", async () => {
  const s = await make();
  const st = stateFor(s);
  st.propose(proposal());
  st.reject();
  assert.equal(s.sync.history.ops.length, 0);
  assert.equal(st.ghost(), null);
  st.propose(proposal());
  st.leave();
  assert.equal(st.pending(), null);
  assert.equal(s.sync.history.ops.length, 0);
});

test("scrub preview equals the fold of the first k ops and moves nothing; commit moves the cursor", async () => {
  const s = await make();
  const st = stateFor(s);
  for (const n of [1, 2, 3]) s.dispatch(plant(n));
  const version = s.state.version;
  const history = s.sync.history;
  for (const k of [0, 1, 2, 3]) {
    st.previewAt(k);
    assert.equal(canonicalJson(st.preview()!), canonicalJson(history.docAt(k)));
  }
  st.previewAt(1);
  assert.equal(s.state.doc.options.A, "Deck 3"); // the real document is the head
  assert.equal(history.cursor, 3);
  assert.equal(s.state.version, version);
  st.commit(1);
  assert.equal(history.cursor, 1);
  assert.equal(st.preview(), null);
  assert.equal(s.state.doc, history.doc);
  assert.equal(s.state.doc.options.A, "Deck 1");
  st.commit(3); // back to the head restores
  assert.equal(s.state.doc.options.A, "Deck 3");
});
