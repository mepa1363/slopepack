// APP-02: the starters offer controller: when to ask, when to drop a stale card, what a failure does.
import test from "node:test";
import assert from "node:assert/strict";
import { Sync, type Transport, type Clock, type ServerDesign } from "../../src/yard/engine/sync.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { createStore } from "../../src/yard/app/store.ts";
import { createOptions, localDay } from "../../src/yard/app/options.ts";
import { createOfferController, type StarterOffer } from "../../src/yard/app/starters.ts";

const hex = (n: number): string => n.toString(16).padStart(32, "0");
let n = 0x100;
const deps = { mint: () => hex(++n), now: () => "2026-12-03" };
class Clk implements Clock {
  private timers: { at: number; fn: () => void }[] = [];
  now = 0;
  setTimeout(fn: () => void, ms: number) { const t = { at: this.now + ms, fn }; this.timers.push(t); return t; }
  clearTimeout(h: unknown) { this.timers = this.timers.filter((t) => t !== h); }
  advance(ms: number) { this.now += ms; for (const t of this.timers.filter((t) => t.at <= this.now)) { this.timers = this.timers.filter((x) => x !== t); t.fn(); } }
}
const storage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const SQUARE = { type: "Polygon", coordinates: [[[705002, 5659022], [705012, 5659022], [705012, 5659030], [705002, 5659030], [705002, 5659022]]] };
const transport = (options: Record<string, string>): Transport => ({
  get: async (): Promise<ServerDesign> => ({ revision: 0, base: emptyDoc(options), log: [], cursor: 0 }),
  post: async (b) => ({ revision: 1, cursor: b.ops.length, engine_values: {} }),
});
const offerFor = (slot: string): StarterOffer => ({
  option: slot, offered: true, label: "L",
  starters: [{
    key: "k", title: "T", blurb: "b", reason: null, sha256: "s",
    ops: [{ op: "add", op_id: hex(0x900), origin: "template", at: "2026-12-03", target: "stamp", id: hex(0x901), kind: "terrace", option: slot, geometry_projected: SQUARE, values: { level_m: { v: 1000, src: "default" } } }],
  }],
});
async function setup(options: Record<string, string>, fetchOffer: (slot: string) => Promise<StarterOffer>) {
  const clock = new Clk();
  const store = createStore(new Sync({ transport: transport(options), storage, clock, key: "x" }), "medium");
  await store.load();
  const controller = createOfferController(store, fetchOffer, deps);
  /** Let the pending edit reach the (fake) server, so the offer may ask again. */
  const settle = async (): Promise<void> => { clock.advance(300); await store.sync.whenIdle(); await tick(); };
  return { store, controller, opts: createOptions(store, deps), settle };
}
const tick = (): Promise<void> => new Promise((r) => setTimeout(r, 0));

test("an empty option is offered once the design is saved", async () => {
  const asked: string[] = [];
  const { controller } = await setup({ A: "Option A" }, async (slot) => { asked.push(slot); return offerFor(slot); });
  await tick();
  assert.deepEqual(asked, ["A"]);
  assert.equal(controller.state().offer?.option, "A");
});

test("a new project with no option is offered starters for A", async () => {
  const asked: string[] = [];
  const { controller } = await setup({}, async (slot) => { asked.push(slot); return offerFor(slot); });
  await tick();
  assert.deepEqual(asked, ["A"]);
  assert.equal(controller.state().offer?.option, "A");
});

test("creating the option by hand drops the card built for the 'create A' case", async () => {
  const { controller, opts } = await setup({}, async (slot) => offerFor(slot));
  await tick();
  assert.ok(controller.state().offer);
  opts.create(); // A now exists and is empty: that card's first op (create A) would be refused
  assert.equal(controller.state().offer, null);
});

test("switching option drops the other option's card at once", async () => {
  const { controller, opts } = await setup({ A: "Option A" }, async (slot) => offerFor(slot));
  await tick();
  assert.equal(controller.state().offer?.option, "A");
  opts.create();
  assert.equal(controller.state().offer, null);
});

test("a slow answer for an option that is no longer active is ignored", async () => {
  let release: (o: StarterOffer) => void = () => {};
  const { controller, opts } = await setup({ A: "Option A" }, (slot) => slot === "A" ? new Promise((r) => { release = r; }) : Promise.resolve(offerFor(slot)));
  await tick();
  opts.create(); // B is active now
  release(offerFor("A"));
  await tick();
  assert.notEqual(controller.state().offer?.option, "A");
});

test("a failed fetch shows nothing and the next change asks again", async () => {
  let calls = 0;
  const { controller, opts, settle } = await setup({ A: "Option A" }, async (slot) => { calls += 1; if (calls === 1) throw new Error("down"); return offerFor(slot); });
  await tick();
  assert.equal(controller.state().offer, null);
  opts.create();
  await settle();
  assert.equal(controller.state().offer?.option, "B");
});

test("skipping hides the offer for that option only", async () => {
  const { controller, opts, settle } = await setup({ A: "Option A" }, async (slot) => offerFor(slot));
  await tick();
  controller.skip();
  assert.equal(controller.state().offer, null);
  opts.create();
  await settle();
  assert.equal(controller.state().offer?.option, "B");
});

test("a refused starter clears the card, reports it, and is not a thrown error", async () => {
  const { controller, store } = await setup({ A: "Option A" }, async (slot) => offerFor(slot));
  await tick();
  const bad = { ...offerFor("A").starters[0]!, ops: [{ op: "add", nonsense: true }] };
  controller.use(bad);
  assert.equal(controller.state().failed, true);
  assert.equal(controller.state().offer, null);
  assert.equal(store.state.doc.stamps.length, 0);
});

test("the op date is the local calendar day, not the UTC one", () => {
  assert.equal(localDay(new Date(2026, 11, 3, 23, 30)), "2026-12-03");
  assert.equal(localDay(new Date(2026, 0, 5, 0, 10)), "2026-01-05");
});

test("changing option clears an armed tool", async () => {
  const { store } = await setup({ A: "Option A", B: "Option B" }, async (slot) => offerFor(slot));
  let cancelled = 0;
  store.setCancelHook(() => { cancelled += 1; });
  store.setTool("t");
  store.setActive("B");
  assert.equal(cancelled, 1);
  assert.equal(store.state.tool, null);
});
