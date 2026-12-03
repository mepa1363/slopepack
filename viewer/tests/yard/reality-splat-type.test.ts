import test from "node:test";
import assert from "node:assert/strict";
import { sniffSplatType } from "../../src/yard/reality/splat-type.ts";

test("header bytes pick the file type", () => {
  assert.equal(sniffSplatType(new Uint8Array([0x70, 0x6c, 0x79, 0x0a])), "ply");
  assert.equal(sniffSplatType(new Uint8Array([0x1f, 0x8b, 8, 0])), "spz");
  assert.equal(sniffSplatType(new Uint8Array(64)), "splat");
});
test("an unrecognised file is refused with a reason", () => {
  assert.throws(() => sniffSplatType(new Uint8Array(10)), /unrecognised splat file/);
});
