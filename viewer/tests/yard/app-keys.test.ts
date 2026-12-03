// Key routing (APP-01): global keys first, then the active surface's keys.
import test from "node:test";
import assert from "node:assert/strict";
import { Sync, type Transport, type Clock, type ServerDesign } from "../../src/yard/engine/sync.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { createStore } from "../../src/yard/app/store.ts";
import { createRegistry } from "../../src/yard/app/registry.ts";
import { bindTools, createPointerRouter, routeKey } from "../../src/yard/app/router.ts";

const id = (n: number): string => n.toString(16).padStart(32, "0");
const SQUARE = { type: "Polygon", coordinates: [[[705002, 5659022], [705012, 5659022], [705012, 5659030], [705002, 5659030], [705002, 5659022]]] };
const stamp = {
  op: "add", op_id: id(1), origin: "hand", at: "2026-12-02", target: "stamp", id: id(0x501), kind: "terrace",
  option: "A", geometry_projected: SQUARE, values: { level_m: { v: 1001, src: "default" } },
};
const clock: Clock = { setTimeout: () => 1, clearTimeout: () => {} };
const storage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const transport: Transport = {
  get: async (): Promise<ServerDesign> => ({ revision: 0, base: emptyDoc({ A: "Patio" }), log: [], cursor: 0 }),
  post: async (b) => ({ revision: 1, cursor: b.ops.length, engine_values: {} }),
};
const key = (k: string, extra: Record<string, unknown> = {}) => ({ key: k, ...extra });
const BODY = { tagName: "BODY" };

async function setup() {
  const store = createStore(new Sync({ transport, storage, clock, key: "k" }), "medium");
  await store.load();
  const log: string[] = [];
  const registry = createRegistry();
  registry.register({
    verb: "light", Panel: (() => null) as never,
    tools: [{
      id: "t",
      cancel: () => { log.push("cancel"); },
      down: () => { log.push("down"); return true; },
      move: () => { log.push("move"); },
      up: () => { log.push("up"); },
    }],
    keys: { x: () => { log.push("x"); } },
  });
  const host = { root: null as never, invalidate: () => {}, setCameraEnabled: () => {} };
  const ctx = { store, host, ground: null as never };
  bindTools(registry, store, ctx);
  return { store, registry, log, ctx };
}

test("digit keys pick a verb; modified keys and typing fields do not", async () => {
  const { store, registry } = await setup();
  assert.equal(routeKey(registry, store, key("3"), BODY), true);
  assert.equal(store.state.verb, "plant");
  assert.equal(routeKey(registry, store, key("5", { ctrlKey: true }), BODY), false);
  assert.equal(routeKey(registry, store, key("5"), { tagName: "INPUT" }), false);
  assert.equal(store.state.verb, "plant");
});

test("z undoes once and Shift+Z redoes once", async () => {
  const { store, registry } = await setup();
  store.dispatch(stamp);
  assert.equal(routeKey(registry, store, key("z"), BODY), true);
  assert.equal(store.state.doc.stamps.length, 0);
  assert.equal(routeKey(registry, store, key("Z", { shiftKey: true }), BODY), true);
  assert.equal(store.state.doc.stamps.length, 1);
});

test("a surface key fires only while its verb is active", async () => {
  const { store, registry, log } = await setup();
  assert.equal(routeKey(registry, store, key("x"), BODY), false);
  store.setVerb("light");
  assert.equal(routeKey(registry, store, key("x"), BODY), true);
  assert.deepEqual(log, ["x"]);
});

test("Escape cancels the active tool once and clears it", async () => {
  const { store, registry, log } = await setup();
  store.setVerb("light");
  store.setTool("t");
  assert.equal(routeKey(registry, store, key("Escape"), BODY), true);
  assert.deepEqual(log, ["cancel"]);
  assert.equal(store.state.tool, null);
});

test("Escape with no tool armed is left to the page", async () => {
  const { store, registry } = await setup();
  assert.equal(routeKey(registry, store, key("Escape"), BODY), false);
});

test("a verb change cancels the armed tool exactly once", async () => {
  const { store, registry, log } = await setup();
  store.setVerb("light");
  store.setTool("t");
  routeKey(registry, store, key("2"), BODY);
  assert.deepEqual(log, ["cancel"]);
  assert.equal(store.state.tool, null);
  assert.equal(store.state.verb, "build");
});

test("Shift decides redo, not the letter's case; a handled key is skipped; letters match case-insensitively", async () => {
  const { store, registry, log } = await setup();
  store.dispatch(stamp);
  assert.equal(routeKey(registry, store, key("Z"), BODY), true); // Caps Lock, no Shift: undo
  assert.equal(store.state.doc.stamps.length, 0);
  assert.equal(routeKey(registry, store, key("z", { defaultPrevented: true }), BODY), false);
  store.setVerb("light");
  assert.equal(routeKey(registry, store, key("X"), BODY), true);
  assert.deepEqual(log, ["x"]);
});

const ptr = (id: number, extra: Record<string, unknown> = {}) => ({ pointerId: id, isPrimary: true, ...extra }) as unknown as PointerEvent;

test("one pointer is followed from down to up; a second finger and a cancel are handled", async () => {
  const { store, registry, log, ctx } = await setup();
  store.setVerb("light");
  store.setTool("t");
  const router = createPointerRouter(registry, store, ctx);
  assert.equal(router.down(ptr(1)), true);
  assert.equal(router.taken, 1);
  assert.equal(router.down(ptr(2, { isPrimary: false })), false);
  router.move(ptr(2));
  router.move(ptr(1));
  router.up(ptr(1));
  assert.equal(router.taken, null);
  assert.deepEqual(log, ["down", "move", "up"]);
  log.length = 0;
  router.down(ptr(3));
  router.cancel(ptr(3));
  assert.deepEqual(log, ["down", "cancel"]);
  assert.equal(router.taken, null);
});
