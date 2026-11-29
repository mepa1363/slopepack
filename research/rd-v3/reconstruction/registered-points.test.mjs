import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import observations from './observations.json' with { type: 'json' };
import { loadRegisteredPoints } from './registered-points.mjs';

for (const [name, site] of Object.entries(observations.sites)) {
  test(`${name} exposes the hashed registered ENU arrays without filling the gap`, async t => {
    const record = site.registeredPoints;
    t.mock.method(globalThis, 'fetch', async url => {
      assert.equal(url.href, new URL(record.file, import.meta.url).href);
      return new Response(await readFile(url));
    });
    const points = await loadRegisteredPoints(name, site.siteHash, site.asset.contentHash);
    assert.equal(points.count, 3934);
    assert.equal(points.positions.length, 11802);
    assert.equal(points.classifications.filter(c => c===2).length, 1984);
    assert.equal(points.classifications.filter(c => c===1).length, 1950);
    let smallestGapDistance = Infinity;
    for (let i=0; i<points.count; i++) {
      if (points.classifications[i]!==2) continue;
      const [e,n,u] = points.positions.subarray(i*3,i*3+3);
      assert.ok(Number.isFinite(u));
      smallestGapDistance = Math.min(smallestGapDistance, Math.hypot(e-10,n+7));
    }
    assert.ok(smallestGapDistance>1.45);
  });
}
test('rejects a wrong site or source before reading, and altered bytes after reading', async t => {
  const obs=observations.sites.moderate;
  const route=t.mock.method(globalThis,'fetch',async url=>{
    const bytes=await readFile(url);
    bytes[0]^=1;
    return new Response(bytes);
  });
  await assert.rejects(loadRegisteredPoints('moderate','wrong',obs.asset.contentHash),/different/);
  await assert.rejects(loadRegisteredPoints('moderate',obs.siteHash,'wrong'),/different/);
  assert.equal(route.mock.callCount(),0);
  await assert.rejects(loadRegisteredPoints('moderate',obs.siteHash,obs.asset.contentHash),/checksum/);
});
