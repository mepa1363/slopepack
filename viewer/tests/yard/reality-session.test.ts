// M8-02: a reality session is read-only. The design document and the terrain are the same bytes afterwards.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { canonicalJson } from "../../src/yard/doc/canonical.ts";
import { sha256Hex } from "../../src/yard/doc/sha256.ts";
import { openRealitySession, type SplatBackend } from "../../src/yard/reality/session.ts";

const fixture = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/reality_align.json", import.meta.url), "utf8"));

function deepFreeze<T>(value: T): T {
  if (value && typeof value === "object" && !Object.isFrozen(value)) {
    Object.freeze(value);
    Object.values(value as object).forEach(deepFreeze);
  }
  return value;
}

test("a full session leaves the design document and the terrain unchanged", async () => {
  const doc = deepFreeze(emptyDoc({ A: "Option A", B: "Option B" }));
  const terrain = Object.freeze({ heights: new Float32Array([1, 2, 3, 4]) }); // typed arrays cannot be frozen: the hash proves it
  const before = { doc: sha256Hex(canonicalJson(doc)), terrain: sha256Hex(Array.from(terrain.heights).join(",")) };
  const shown: object[] = [];
  const backend: SplatBackend = {
    name: "fake",
    async load() { return { count: 4, centres: () => new Float32Array(12) }; },
    show(placement) { shown.push(placement.pose); },
    hide() {},
    dispose() {},
  };
  const session = openRealitySession({ doc, terrain, backend });
  assert.deepEqual(Object.keys(session).sort(), ["align", "close", "hide", "show"]);
  const aligned = await session.align({ file: new Uint8Array(1), pairs: fixture.splat.map((p: number[], i: number) => ({
    splat: p, surveyed: fixture.surveyed[i].map((v: number, k: number) => v - fixture.origin[k]) })), survey_sigma_m: 0.02 });
  assert.equal(aligned.status, "pass");
  await session.show();
  session.hide();
  session.close();
  assert.equal(shown.length, 1);
  assert.ok(Math.abs((shown[0] as { heading_deg: number }).heading_deg - 30) < 1e-9);
  assert.deepEqual({ doc: sha256Hex(canonicalJson(doc)), terrain: sha256Hex(Array.from(terrain.heights).join(",")) }, before);
});

test("a splat that is not aligned is never shown", async () => {
  let shownCount = 0;
  const backend: SplatBackend = {
    name: "fake", async load() { return { count: 1, centres: () => new Float32Array(3) }; },
    show() { shownCount++; }, hide() {}, dispose() {},
  };
  const session = openRealitySession({ doc: emptyDoc(), terrain: { heights: new Float32Array(1) }, backend });
  let message = "";
  try { await session.show(); } catch (error) { message = (error as Error).message; }
  assert.match(message, /not aligned/);
  assert.equal(shownCount, 0);
});
