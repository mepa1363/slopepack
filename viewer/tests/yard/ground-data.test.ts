// Run with: node --test tests/yard/ground-data.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { groundSigma, heightAtProjected } from "../../src/yard/app/ground-data.ts";

test("groundSigma is the worst sigma_v_m among the DEM's status classes, null when none", () => {
  const prov = (s: number | null) => ({ sigma_v_m: s }) as any;
  assert.equal(groundSigma({ provenance: { dem: { measured: prov(0.2), inferred: prov(0.5) } } }), 0.5);
  assert.equal(groundSigma({ provenance: { dem: { measured: prov(null) } } }), null);
  assert.equal(groundSigma({ provenance: {} }), null);
});

test("heightAtProjected subtracts the origin from the point and adds its height back", () => {
  const g = { terrain: {} as any, origin: { e: 705000, n: 5659000, h: 1000 } as any };
  const at = heightAtProjected(g, (_t, x, y) => (x === 10 && y === 20 ? { h: 0.5 } : "off the data"));
  assert.equal(at(705010, 5659020), 1000.5);
  assert.equal(at(705011, 5659020), null);
});
