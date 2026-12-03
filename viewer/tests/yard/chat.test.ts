// M6-04: chat edits arrive as a pending diff. A ghost shows the change; Accept adds exactly one `batch`
// with origin "chat" to the log; Reject adds nothing. The batch is the server's golden "widen_feet" (ADR 0025).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { History } from "../../src/yard/doc/history.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import type { Doc } from "../../src/yard/doc/document.ts";
import { ChatSession, chatVisibility, type Proposal } from "../../src/yard/hud/chat-model.ts";
import * as copy from "../../src/yard/hud/copy.ts";

const read = (p: string) => JSON.parse(readFileSync(new URL(`../../../tests/fixtures/${p}`, import.meta.url), "utf8"));
const BEFORE = read("yard/chat/before.json") as Doc;
const BATCH = read("chat/ops/widen_feet.json");
const DECK = "d".repeat(32);
const proposal = (): Proposal => ({ outcome: "proposed", text: "I changed Deck 1: width_m 3.60 m + 0.61 m. Not checked yet.", batch: structuredClone(BATCH), objects: [DECK] });
const sync = (h: History) => ({ dispatch: (op: unknown) => { h.push(op); } });

test("the ghost shows the widened deck and names it as changed; the real document is untouched", () => {
  const h = new History(BEFORE);
  const session = new ChatSession();
  session.propose(proposal());
  const ghost = session.ghost(h.doc)!;
  assert.deepEqual([ghost.added, ghost.changed, ghost.removed], [[], [DECK], []]);
  assert.equal(ghost.doc.objects[0]!.params.width_m!.value, 4.2096);
  assert.equal(h.doc.objects[0]!.params.width_m!.value, 3.6);
  assert.equal(h.ops.length, 0);
});

test("Accept adds exactly one batch with origin chat; the document becomes the ghost", () => {
  const h = new History(BEFORE);
  const session = new ChatSession();
  session.propose(proposal());
  const ghost = session.ghost(h.doc)!;
  session.accept(sync(h));
  assert.equal(h.ops.length, 1);
  assert.equal((h.ops[0] as { op: string }).op, "batch");
  assert.equal((h.ops[0] as { origin: string }).origin, "chat");
  assert.deepEqual(h.ops[0], BATCH);
  assert.equal(canonicalJson(h.doc), canonicalJson(ghost.doc));
  assert.equal(session.pending, null);
});

test("Reject adds nothing and clears the ghost", () => {
  const h = new History(BEFORE);
  const session = new ChatSession();
  session.propose(proposal());
  session.reject();
  assert.equal(h.ops.length, 0);
  assert.equal(session.pending, null);
  assert.equal(session.ghost(h.doc), null);
});

test("a proposal that no longer applies is dropped with a reason, and nothing is dispatched", () => {
  const h = new History(BEFORE);
  const session = new ChatSession();
  session.propose(proposal());
  const gone = structuredClone(BEFORE);
  gone.objects = [];
  gone.tombstones = [DECK];
  assert.throws(() => session.accept(sync(new History(gone))), /./);
  assert.equal(session.pending, null);
  assert.equal(session.lastProblem, copy.chatStale);
  assert.equal(h.ops.length, 0);
});

test("only a proposed reply with a chat batch can be pending", () => {
  const session = new ChatSession();
  assert.throws(() => session.propose({ ...proposal(), outcome: "applied" } as never));
  assert.throws(() => session.propose({ ...proposal(), batch: { ...BATCH, origin: "hand" } }));
  assert.equal(session.pending, null);
});

test("a new proposal replaces the old one; the old one is never accepted by mistake", () => {
  const session = new ChatSession();
  session.propose(proposal());
  const second = proposal();
  second.batch = { ...BATCH, op_id: "f".repeat(32) };
  session.propose(second);
  const h = new History(BEFORE);
  session.accept(sync(h));
  assert.equal((h.ops[0] as { op_id: string }).op_id, "f".repeat(32));
});

test("chat is hidden with the server's reason when there is no key, and shown when there is", () => {
  const off = chatVisibility({ available: false, reason: "Chat is off: set ANTHROPIC_API_KEY." });
  assert.deepEqual(off, { visible: false, reason: "Chat is off: set ANTHROPIC_API_KEY." });
  assert.deepEqual(chatVisibility({ available: false, reason: null }), { visible: false, reason: copy.chatOff });
  assert.deepEqual(chatVisibility({ available: true, reason: null }), { visible: true, reason: null });
});
