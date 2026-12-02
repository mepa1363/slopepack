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

const grid: Grid = { x0: 0, yTop: 5, cell: 1, nx: 7, ny: 5 };

test("raster helpers have exact answers (non-square grid, plane z = 0.3x + 0.2y + 1)", () => {
  assert.deepEqual(cellCentre(grid, 0, 0), [0.5, 4.5]);
  assert.deepEqual(cellCentre(grid, 4, 6), [6.5, 0.5]);
  const sq: [number, number][] = [[0, 0], [4, 0], [4, 4], [0, 4]];
  assert.equal(pointInRing(2, 2, sq), true);
  assert.equal(pointInRing(5, 2, sq), false);
  assert.equal(distToSegment(2, 3, 0, 0, 4, 0), 3);
  assert.equal(distToSegment(-3, 4, 0, 0, 4, 0), 5);
  const f = (x: number, y: number) => 0.3 * x + 0.2 * y + 1;
  const z = new Float64Array(grid.nx * grid.ny);
  for (let r = 0; r < grid.ny; r++)
    for (let c = 0; c < grid.nx; c++) {
      const [x, y] = cellCentre(grid, r, c);
      z[r * grid.nx + c] = f(x, y);
    }
  for (const [x, y] of [[3.3, 2.7], [0.5, 4.5], [1.2, 4.4], [5.9, 1.6]])
    assert.ok(Math.abs(sampleBilinear(z, grid, x, y) - f(x, y)) < 1e-12, `${x},${y}`);
  // the last row/column of centres has no 4th neighbour: NaN, exactly as terrain.sample_bilinear
  assert.ok(Number.isNaN(sampleBilinear(z, grid, 6.5, 2)));
  assert.ok(Number.isNaN(sampleBilinear(z, grid, 3, 0.5)));
  // outside the hull of cell centres: NaN, never a guess
  assert.ok(Number.isNaN(sampleBilinear(z, grid, 0.2, 2)));
  assert.ok(Number.isNaN(sampleBilinear(z, grid, -50, 2)));
  assert.ok(Number.isNaN(sampleBilinear(z, grid, 1e6, 2)));
  // a non-finite neighbour gives NaN
  z[2 * grid.nx + 3] = NaN;
  assert.ok(Number.isNaN(sampleBilinear(z, grid, 3.4, 2.6)));
});

test("a malformed request gets a coded reply instead of silence", async () => {
  const ch = new MessageChannel();
  bindKernel(ch.port1 as never);
  const reply = new Promise<{ ok: boolean; code?: string; id?: number }>((resolve) => {
    ch.port2.onmessage = (e) => resolve(e.data);
  });
  ch.port2.postMessage({ v: PROTOCOL_VERSION, id: 7, op: "echo" });
  const r = await reply;
  assert.deepEqual([r.ok, r.code, r.id], [false, "bad_request", 7]);
  ch.port1.close();
  ch.port2.close();
});
