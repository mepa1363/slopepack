// The engine's review of a freehand stroke (ADR 0024): POST /drawings/preview. The engine cleans the
// stroke and writes every sentence of the report; this only carries the request and the answer.
import type { Point } from "../../../../pack.ts";
import type { DrawPreview } from "../../../interact/freehand.ts";

export interface PreviewEnv {
  projectId: string;
  headers: Record<string, string>;
  fetchImpl: (url: string, init?: RequestInit) => Promise<Response>;
}
/** An answer the engine wrote in words for the owner. Anything else (a network failure) is not shown raw. */
export class PreviewError extends Error {}

export interface PreviewRequest { option: string; stroke: Point[]; cleanup: boolean }

/** A client that remembers the project revision the engine last named, so a stale one is retried once. */
export function createPreviewClient(env: PreviewEnv): { request(body: PreviewRequest): Promise<DrawPreview> } {
  let revision = 0;
  const url = `/api/v1/projects/${encodeURIComponent(env.projectId)}/drawings/preview`;
  const call = (body: PreviewRequest): Promise<Response> =>
    env.fetchImpl(url, {
      method: "POST", headers: { "Content-Type": "application/json", ...env.headers },
      body: JSON.stringify({ expected_revision: revision, ...body }),
    });
  return {
    async request(body) {
      let reply = await call(body);
      if (reply.status === 409) {
        const stale = (await reply.json().catch(() => ({}))) as { code?: string; current?: number };
        if (stale.code === "stale_revision" && typeof stale.current === "number") {
          revision = stale.current;
          reply = await call(body);
        } else throw new PreviewError(String((stale as { message?: string }).message ?? "The drawing could not be checked."));
      }
      if (reply.ok) return (await reply.json()) as DrawPreview;
      const failure = (await reply.json().catch(() => ({}))) as { message?: string };
      throw new PreviewError(failure.message ?? "The drawing could not be checked.");
    },
  };
}

/** Option A when the design has it, else the first option. */
export function activeOption(options: Record<string, string>): string {
  return "A" in options ? "A" : Object.keys(options)[0] ?? "A";
}
