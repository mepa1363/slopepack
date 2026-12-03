import test from "node:test";
import assert from "node:assert/strict";
import { YARD_FACES, loadYardFonts } from "../../src/yard/hud/fonts.ts";

test("all faces loaded: ready", async () => {
  const r = await loadYardFonts({ load: async () => [{ status: "loaded" } as FontFace] });
  assert.deepEqual(r, { status: "ready", missing: [] });
});

test("a face that did not load is named and the result is the system-font fallback", async () => {
  const gone = YARD_FACES[2];
  const r = await loadYardFonts({ load: async (spec: string) => (spec === gone ? [] : [{ status: "loaded" } as FontFace]) });
  assert.equal(r.status, "fallback");
  assert.deepEqual(r.missing, [gone]);
});
