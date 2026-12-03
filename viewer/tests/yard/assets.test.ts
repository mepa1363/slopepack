// Run with: node --test tests/yard/assets.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { loadCategory, loadManifest, type FetchLike } from "../../src/yard/catalog/assets.ts";

const MANIFEST = {
  version: 1,
  assets: [
    { id: "props/a", path: "props/a.glb", sha256: "0".repeat(64), bytes: 10, licence: "CC0-1.0", source_url: "https://x.test/a", author: null, category: "props", tier: "low", triangles: 1 },
    { id: "plants/b", path: "plants/b.glb", sha256: "1".repeat(64), bytes: 20, licence: "CC0-1.0", source_url: "https://x.test/b", author: null, category: "plants", tier: "low", triangles: 2 },
  ],
};

function fake(body: unknown, ok = true): { fn: FetchLike; calls: string[] } {
  const calls: string[] = [];
  const fn: FetchLike = async (url) => {
    calls.push(url);
    return { ok, status: ok ? 200 : 404, json: async () => body };
  };
  return { fn, calls };
}

test("nothing is fetched until a category is asked for, then exactly once", async () => {
  const f = fake(MANIFEST);
  assert.equal(f.calls.length, 0);
  const props = await loadCategory("props", f.fn);
  const plants = await loadCategory("plants", f.fn);
  assert.deepEqual(props.map((a) => a.id), ["props/a"]);
  assert.deepEqual(plants.map((a) => a.id), ["plants/b"]);
  assert.deepEqual(f.calls, ["yard-assets/manifest.json"]);
});

test("a category with no assets is an empty list, not an error", async () => {
  assert.deepEqual(await loadCategory("sounds", fake(MANIFEST).fn), []);
});

test("a failed fetch rejects and is retried on the next open", async () => {
  const bad = fake(null, false);
  await assert.rejects(loadManifest(bad.fn), /HTTP 404/);
  await assert.rejects(loadManifest(bad.fn), /HTTP 404/);
  assert.equal(bad.calls.length, 2);
});

test("an unknown manifest version is refused", async () => {
  await assert.rejects(loadManifest(fake({ version: 2, assets: [] }).fn), /unsupported/);
});
