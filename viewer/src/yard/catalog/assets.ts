// Asset manifest loader (spec §9.3, M4-06). The manifest is fetched on the first Build drawer open,
// never at startup, so a pack that never opens the drawer pays nothing. Models are CC0 only; every
// record carries its licence, source URL and sha256 (checked in CI by tests/yard/test_assets_manifest.py).

export type AssetCategory = "props" | "plants" | "sounds" | "textures" | "fonts";
export type AssetTier = "low" | "medium" | "high";

export interface AssetRecord {
  id: string;
  path: string;
  sha256: string;
  bytes: number;
  licence: string;
  source_url: string;
  author: string | null;
  category: AssetCategory;
  tier: AssetTier;
  triangles: number;
}

export interface AssetManifest {
  version: 1;
  assets: AssetRecord[];
}

export type FetchLike = (url: string) => Promise<{ ok: boolean; status: number; json(): Promise<unknown> }>;

/** Where the built manifest and models are served from (ADR 0029, M4 notes). */
export const ASSET_BASE = "yard-assets/";

const defaultFetch: FetchLike = (u) => fetch(u);
const cache = new Map<FetchLike, Promise<AssetManifest>>();

function parse(raw: unknown): AssetManifest {
  const m = raw as Partial<AssetManifest> | null;
  if (!m || m.version !== 1 || !Array.isArray(m.assets)) throw new Error("asset manifest: unsupported version or shape");
  return m as AssetManifest;
}

/** Fetch the manifest once per fetch function; a failed fetch is not cached, so a later open retries. */
export function loadManifest(fetchFn: FetchLike = defaultFetch): Promise<AssetManifest> {
  let p = cache.get(fetchFn);
  if (!p) {
    p = fetchFn(`${ASSET_BASE}manifest.json`)
      .then((r) => {
        if (!r.ok) throw new Error(`asset manifest: HTTP ${r.status}`);
        return r.json();
      })
      .then(parse);
    cache.set(fetchFn, p);
    p.catch(() => cache.delete(fetchFn));
  }
  return p;
}

/** The records of one category. Empty until the owner approves and builds the assets. */
export async function loadCategory(category: AssetCategory, fetchFn?: FetchLike): Promise<AssetRecord[]> {
  return (await loadManifest(fetchFn)).assets.filter((a) => a.category === category);
}
