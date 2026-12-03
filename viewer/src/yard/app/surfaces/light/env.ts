// What Light needs from the app that the surface contract does not carry yet. The API is built here from
// the same session the app's Sync uses; the renderer and ground come from `ctx.ground` when the app
// publishes it, and are absent otherwise (Light then says so instead of faking them).
import type { AppContext } from "../../surface.ts";

/** Calls under `/api/v1/projects/<id>`; `path` has no leading slash. */
export interface LightApi {
  readonly projectId: string;
  get(path: string): Promise<Response>;
  post(path: string, body: BodyInit, contentType?: string): Promise<Response>;
}

export function createApi(projectId: string, fetchImpl: typeof fetch = (...a) => fetch(...a)): LightApi {
  const base = `/api/v1/projects/${encodeURIComponent(projectId)}`;
  const session = (): Record<string, string> => ({ "X-Studio-Session": sessionStorage.getItem("slopepack-session") ?? "" });
  const url = (path: string): string => (path === "" ? base : `${base}/${path}`);
  return {
    projectId,
    get: (path) => fetchImpl(url(path), { headers: session() }),
    post: (path, body, contentType = "application/json") =>
      fetchImpl(url(path), { method: "POST", headers: { ...session(), "Content-Type": contentType }, body }),
  };
}

export function activeProjectId(): string | null {
  try {
    const last = JSON.parse(localStorage.getItem("sp-active") ?? "null") as { id?: string } | null;
    return last?.id ?? null;
  } catch {
    return null;
  }
}

/** The renderer when the app offers one (needed for shadows and the realistic look's KTX2 support). */
export interface LightRenderer {
  shadowMap: { enabled: boolean };
  [key: string]: unknown;
}
export function rendererOf(ctx: AppContext): LightRenderer | undefined {
  const ground = (ctx as { ground?: { renderer?: LightRenderer } }).ground;
  return ground?.renderer;
}
