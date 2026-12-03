// The project's measured site for the 3D view (APP-03): pack.json and the terrain, the same files
// Studio reads. The transport is injected, so node can test it and the app adds the session header.
import { decodeTerrain, inflateGzip, type Pack, type Terrain } from "../../pack.ts";

export interface Site { pack: Pack; terrain: Terrain }
export type GetJson = <T>(path: string) => Promise<T>;
export type GetBytes = (path: string) => Promise<ArrayBuffer>;

/** The site model is not built yet: the yard has no ground to stand on. */
export class SiteNotReady extends Error {
  constructor() { super("site model not ready"); this.name = "SiteNotReady"; }
}

export const artifactPrefix = (projectId: string, previewId: string | undefined): string =>
  `/projects/${encodeURIComponent(projectId)}/artifacts/${previewId ? previewId + "/" : ""}`;

export async function loadSite(projectId: string, getJson: GetJson, getBytes: GetBytes): Promise<Site> {
  const project = await getJson<{ ready: boolean; preview_id?: string }>(`/projects/${encodeURIComponent(projectId)}`);
  if (!project.ready) throw new SiteNotReady();
  const prefix = artifactPrefix(projectId, project.preview_id);
  const pack = await getJson<Pack>(prefix + "pack.json");
  const compressed = pack.heightfield.encoding === "gzip";
  const bin = await getBytes(prefix + (compressed ? "terrain.bin.gz" : "terrain.bin"));
  return { pack, terrain: decodeTerrain(pack, compressed ? await inflateGzip(bin) : bin) };
}
