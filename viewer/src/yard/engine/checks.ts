// The engine's checks for the Shape surface: read checks.json, and run the check job on the saved design.
// `fetchImpl` and `sleep` are injected. A failed job throws the engine's own message, unchanged.
import type { ChecksDoc } from "../../pack.ts";
import * as copy from "../hud/copy.ts";

export interface FetchInit { method?: string; headers?: Record<string, string>; body?: string }
export interface ChecksOptions {
  fetchImpl: (url: string, init?: FetchInit) => Promise<{ ok: boolean; status: number; json(): Promise<any> }>;
  projectId: string;
  headers?: Record<string, string>;
  sleep?: (ms: number) => Promise<void>;
}
export interface ChecksReply { status: "current" | "stale" | "missing"; document: ChecksDoc | null; revision?: number }

export const POLL_MS = 350;
export const POLL_LIMIT = 240;
const FAILED = ["failed", "cancelled", "interrupted"];

export function checksApi(o: ChecksOptions) {
  const base = `/api/v1/projects/${encodeURIComponent(o.projectId)}`;
  const sleep = o.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
  const call = async (url: string, init?: { method: string; body: string }): Promise<any> => {
    const reply = await o.fetchImpl(url, { ...init, headers: { ...(init ? { "Content-Type": "application/json" } : {}), ...o.headers } });
    if (reply.ok) return reply.json();
    const body = await reply.json().catch(() => ({}));
    throw new Error(typeof body?.message === "string" ? body.message : copy.shapeEngineNoAnswer);
  };
  return {
    checks: (): Promise<ChecksReply> => call(`${base}/checks`),
    async revision(): Promise<number> { return (await call(`${base}/design`)).revision as number; },
    /** Run the check job for `revision`; resolves when it has succeeded, throws the engine's message when it did not. */
    async runCheck(revision: number): Promise<void> {
      let job = await call(`${base}/jobs`, { method: "POST", body: JSON.stringify({ job: { kind: "check", expected_revision: revision } }) });
      for (let i = 0; i < POLL_LIMIT; i++) {
        if (job.state === "succeeded") return;
        if (FAILED.includes(job.state)) throw new Error(typeof job.error?.message === "string" ? job.error.message : copy.shapeCheckUnfinished);
        await sleep(POLL_MS);
        job = await call(`/api/v1/jobs/${encodeURIComponent(job.id)}`);
      }
      throw new Error(copy.shapeCheckTooLong);
    },
  };
}

/** The project the Studio last opened (the key the app mount also reads), or null. */
export function activeProjectId(storage: { getItem(key: string): string | null }): string | null {
  try {
    return (JSON.parse(storage.getItem("sp-active") ?? "null") as { id?: string } | null)?.id ?? null;
  } catch {
    return null;
  }
}
