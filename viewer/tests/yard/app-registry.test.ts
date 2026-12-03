// The surface registry (APP-01): order, duplicates and reserved keys.
import test from "node:test";
import assert from "node:assert/strict";
import { createRegistry } from "../../src/yard/app/registry.ts";
import type { Surface } from "../../src/yard/app/surface.ts";

const throwsMsg = (fn: () => unknown, text: string): void => {
  let caught: unknown = null;
  try { fn(); } catch (e) { caught = e; }
  assert.equal((caught as Error | null)?.message, text);
};
const surface = (verb: Surface["verb"], keys?: Surface["keys"]): Surface => ({ verb, Panel: (() => null) as never, keys });

test("verbs() lists registered verbs in rail order, not registration order", () => {
  const r = createRegistry();
  r.register(surface("light"));
  r.register(surface("shape"));
  assert.deepEqual(r.verbs(), ["shape", "light"]);
  assert.equal(r.get("light")?.verb, "light");
  assert.equal(r.get("plant"), undefined);
});

test("a second surface for one verb is refused", () => {
  const r = createRegistry();
  r.register(surface("light"));
  throwsMsg(() => r.register(surface("light")), 'surface for verb "light" is already registered');
});

test("a surface may not bind a reserved key", () => {
  const r = createRegistry();
  throwsMsg(() => r.register(surface("light", { z: () => {} })), 'surface "light" key "z" is reserved');
  throwsMsg(() => r.register(surface("light", { "3": () => {} })), 'surface "light" key "3" is reserved');
  r.register(surface("light", { x: () => {} }));
  assert.deepEqual(r.verbs(), ["light"]);
});
