// The compare surface's engine calls (SURF-compare): checks, chat status, the design revision and a
// chat proposal. The key stays on the server; the browser never sees it. `fetchImpl` and `sleep` are injected.
import type { ChecksDoc } from "../../../../pack.ts";
import * as copy from "../../../hud/copy.ts";
import type { Proposal } from "../../../hud/chat-model.ts";

export interface FetchInit { method?: string; headers?: Record<string, string>; body?: string }
export interface ApiOptions {
  fetchImpl: (url: string, init?: FetchInit) => Promise<{ ok: boolean; status: number; json(): Promise<any> }>;
  projectId: string;
  headers?: Record<string, string>;
  sleep?: (ms: number) => Promise<void>;
}
export interface ChecksReply { status: "current" | "stale" | "missing"; document: ChecksDoc | null }
export interface ChatStatus { available: boolean; reason: string | null; sends: string[]; not_sent: string[] }
export type ProposeResult = Proposal | { problem: string } | { outcome: string; text: string };

const POLL_MS = 250;
const POLL_LIMIT = 240;

export function projectApi(o: ApiOptions) {
  const base = `/api/v1/projects/${encodeURIComponent(o.projectId)}`;
  const sleep = o.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
  const call = async (url: string, init?: { method: string; body: string }): Promise<any> => {
    const reply = await o.fetchImpl(url, {
      ...init,
      headers: { ...(init ? { "Content-Type": "application/json" } : {}), ...o.headers },
    });
    if (!reply.ok) {
      const body = await reply.json().catch(() => ({}));
      throw new Error(typeof body?.message === "string" ? body.message : copy.chatFailed);
    }
    return reply.json();
  };
  return {
    checks: (): Promise<ChecksReply> => call(`${base}/checks`),
    chatStatus: (): Promise<ChatStatus> => call(`${base}/chat`),
    async revision(): Promise<number> { return (await call(`${base}/design`)).revision as number; },
    /** Ask the server to compile `message` into a chat batch. Nothing is published until Accept. */
    async propose(revision: number, message: string, option: string, acknowledged: boolean): Promise<ProposeResult> {
      let job = await call(`${base}/chat`, {
        method: "POST",
        body: JSON.stringify({ expected_revision: revision, message, option, acknowledged, propose: true }),
      });
      for (let i = 0; i < POLL_LIMIT; i++) {
        if (job.state === "succeeded") return job.result as ProposeResult;
        if (["failed", "cancelled", "interrupted"].includes(job.state)) return { problem: typeof job.error?.message === "string" ? job.error.message : copy.chatFailed };
        await sleep(POLL_MS);
        job = await call(`/api/v1/jobs/${encodeURIComponent(job.id)}`);
      }
      return { problem: copy.chatTimedOut };
    },
  };
}

/** The project the Studio last opened (the same key the app mount reads). */
export function activeProjectId(storage: { getItem(key: string): string | null }): string | null {
  try {
    const last = JSON.parse(storage.getItem("sp-active") ?? "null") as { id?: string } | null;
    return last?.id ?? null;
  } catch {
    return null;
  }
}
