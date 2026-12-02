// Run with: node --test tests/yard/kernel.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { KernelClient } from "../../src/yard/kernel/client.ts";
import { bindKernel } from "../../src/yard/kernel/handler.ts";
import { PROTOCOL_VERSION } from "../../src/yard/kernel/protocol.ts";
import {
  cellCentre,
  distToSegment,
  pointInRing,
  sampleBilinear,
  type Grid,
} from "../../src/yard/kernel/raster.ts";

function pair() {
  const ch = new MessageChannel();
  bindKernel(ch.port1 as never);
  const client = new KernelClient(ch.port2 as never);
  return { ch, client };
}

test("512x512 Float32Array round-trips with identical bytes and the original is detached", async () => {
  const { ch, client } = pair();
  const n = 512 * 512;
  const a = new Float32Array(n);
  for (let i = 0; i < n; i++) a[i] = Math.fround(Math.sin(i * 0.37) * 123.456);
  const expected = new Uint8Array(a.slice().buffer);
  const back = await client.echo(a);
  assert.equal(a.buffer.byteLength, 0, "original buffer must be transferred, not copied");
  assert.equal(a.length, 0);
  assert.equal(back.length, n);
  assert.deepEqual(new Uint8Array(back.buffer), expected);
  ch.port1.close();
  ch.port2.close();
});

test("a wrong protocol version is refused with a coded error", async () => {
  const ch = new MessageChannel();
  bindKernel(ch.port1 as never);
  const reply = new Promise<{ ok: boolean; code?: string }>((resolve) => {
    ch.port2.onmessage = (e) => resolve(e.data);
  });
  ch.port2.postMessage({ v: PROTOCOL_VERSION + 1, id: 1, op: "echo", data: new Float32Array(1) });
  const r = await reply;
  assert.equal(r.ok, false);
  assert.equal(r.code, "protocol_version");
  ch.port1.close();
  ch.port2.close();
});

const grid: Grid = { x0: 0, yTop: 10, cell: 1, nx: 10, ny: 10 };

test("raster helpers have exact answers", () => {
  assert.deepEqual(cellCentre(grid, 0, 0), [0.5, 9.5]);
  assert.deepEqual(cellCentre(grid, 9, 2), [2.5, 0.5]);
  const sq: [number, number][] = [[0, 0], [4, 0], [4, 4], [0, 4]];
  assert.equal(pointInRing(2, 2, sq), true);
  assert.equal(pointInRing(5, 2, sq), false);
  assert.equal(distToSegment(2, 3, 0, 0, 4, 0), 3);
  assert.equal(distToSegment(-3, 4, 0, 0, 4, 0), 5);
  // plane z = 0.2*y sampled at cell centres: bilinear is exact on a plane
  const z = new Float64Array(100);
  for (let r = 0; r < 10; r++) for (let c = 0; c < 10; c++) z[r * 10 + c] = 0.2 * cellCentre(grid, r, c)[1];
  assert.ok(Math.abs(sampleBilinear(z, grid, 3.3, 4.7) - 0.2 * 4.7) < 1e-12);
});
