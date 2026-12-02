// Run with: node --test tests/yard/solids.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { stepsSolid, wallSolid, wasmLoaded } from "../../src/yard/kernel/solids.ts";

test("the WASM is not loaded until the first solid is requested", () => {
  assert.equal(wasmLoaded(), false);
});

test("a 5 m x 0.2 m x 1.0 m wall is one manifold of volume 1.000 m3 (plan M3-06)", async () => {
  const s = await wallSolid(5, 0.2, 1.0);
  assert.ok(Math.abs(s.volume - 1.0) < 1e-6, String(s.volume));
  assert.equal(s.isManifold, true);
  assert.ok(s.triangles >= 12);
  assert.equal(wasmLoaded(), true);
});

test("steps: 6 risers of 0.17 m, 5 treads of 0.30 m, 1.2 m wide, solid down to the base", async () => {
  // tread k (1..5) is a block 0.17*k high and 0.30 m deep: volume = 1.2 * 0.30 * 0.17 * (1+2+3+4+5)
  const s = await stepsSolid({ risers: 6, riser_m: 0.17, tread_m: 0.3, width_m: 1.2 });
  const expected = 1.2 * 0.3 * 0.17 * 15;
  assert.ok(Math.abs(s.volume - expected) < 1e-6, `${s.volume} vs ${expected}`);
  assert.equal(s.isManifold, true);
});

test("a bad size is refused", async () => {
  for (const bad of [() => wallSolid(0, 0.2, 1), () => wallSolid(5, -0.2, 1)]) {
    let failed = false;
    await bad().catch(() => (failed = true));
    assert.equal(failed, true);
  }
});
