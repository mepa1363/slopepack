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

import { wallMesh } from "../../src/yard/kernel/solids.ts";
import { handleSolids, SOLIDS_PROTOCOL_VERSION } from "../../src/yard/kernel/solids-handler.ts";

function signedVolume(p: Float32Array, idx: Uint32Array): number {
  let v = 0;
  for (let t = 0; t < idx.length; t += 3) {
    const [a, b, c] = [idx[t]! * 3, idx[t + 1]! * 3, idx[t + 2]! * 3];
    v += (p[a]! * (p[b + 1]! * p[c + 2]! - p[b + 2]! * p[c + 1]!) - p[a + 1]! * (p[b]! * p[c + 2]! - p[b + 2]! * p[c]!) + p[a + 2]! * (p[b]! * p[c + 1]! - p[b + 1]! * p[c]!)) / 6;
  }
  return v;
}

test("the wall mesh handed to the page is the same 1.000 m3 manifold: signed volume 1.000 +- 1e-6, bounds 5 x 0.2 x 1", async () => {
  const m = await wallMesh(5, 0.2, 1.0);
  assert.equal(m.info.isManifold, true);
  assert.ok(Math.abs(m.info.volume - 1) < 1e-6);
  assert.ok(Math.abs(signedVolume(m.positions, m.indices) - 1) < 1e-6);
  const hi = [0, 0, 0];
  for (let i = 0; i < m.positions.length; i++) hi[i % 3] = Math.max(hi[i % 3]!, m.positions[i]!);
  assert.deepEqual(hi.map((v) => Math.round(v * 1e6) / 1e6), [5, 0.2, 1]);
});

test("the solids handler answers with a coded error, never a throw", async () => {
  const bad = await handleSolids({ v: 99, id: 7, op: "wall", length: 5, thickness: 0.2, height: 1 } as never);
  assert.deepEqual([bad.res.ok, (bad.res as { code: string }).code, bad.res.id], [false, "protocol_version", 7]);
  const neg = await handleSolids({ v: SOLIDS_PROTOCOL_VERSION, id: 8, op: "wall", length: -1, thickness: 0.2, height: 1 });
  assert.deepEqual([neg.res.ok, (neg.res as { code: string }).code], [false, "bad_request"]);
  const ok = await handleSolids({ v: SOLIDS_PROTOCOL_VERSION, id: 9, op: "wall", length: 5, thickness: 0.2, height: 1 });
  assert.equal(ok.res.ok, true);
  assert.equal(ok.transfer.length, 2, "both mesh buffers are transferred, not copied");
  const clone = structuredClone(ok.res, { transfer: ok.transfer }) as typeof ok.res & { mesh: { positions: Float32Array } };
  assert.equal((ok.res as { mesh: { positions: Float32Array } }).mesh.positions.byteLength, 0, "the sender's buffer is detached");
  assert.ok(clone.mesh.positions.byteLength > 0);
});
