import observations from './observations.json' with { type: 'json' };

// Static URLs also let Vite include each binary in an offline editor build.
const urls = new Map([
  ['flat', new URL('./evidence/flat-registered.bin', import.meta.url)],
  ['moderate', new URL('./evidence/moderate-registered.bin', import.meta.url)],
  ['steep', new URL('./evidence/steep-registered.bin', import.meta.url)],
]);

export async function loadRegisteredPoints(siteName, expectedSiteHash, expectedNpzHash) {
  const url = urls.get(siteName);
  const site = observations.sites[siteName];
  if (!url || site.siteHash !== expectedSiteHash || site.asset.contentHash !== expectedNpzHash) {
    throw new Error('Registered observations belong to a different site or source');
  }
  const record = site.registeredPoints;
  if (record.schema !== 1 || record.sourceHash !== expectedNpzHash || site.registration.accepted.mode !== 'registered') {
    throw new Error('Registered observations lack an accepted source transform');
  }
  const response = await fetch(url);
  if (!response.ok) throw new Error('Registered point file is unavailable');
  const bytes = await response.arrayBuffer();
  if (bytes.byteLength !== record.byteLength || record.byteLength !== record.count * 13) {
    throw new Error('Registered point count differs from the observation record');
  }
  const hashBytes = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  const digest = Array.from(hashBytes, byte => byte.toString(16).padStart(2, '0')).join('');
  if (digest !== record.contentHash) throw new Error('Registered point checksum differs');
  const values = new DataView(bytes);
  const positions = new Float32Array(record.count * 3);
  for (let i = 0; i < positions.length; i++) positions[i] = values.getFloat32(i * 4, true);
  return {
    count: record.count,
    positions,
    classifications: new Uint8Array(bytes, positions.byteLength, record.count),
    sourceHash: record.sourceHash,
    contentHash: digest,
  };
}
