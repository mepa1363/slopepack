// The HTTP transport for Sync: GET /design and POST /design/ops. `fetchImpl` and `headers` are
// injected so the module has no hidden browser dependency (Studio supplies the session header).
import { ApiError, type PostBody, type PostResult, type ServerDesign, type Transport } from "./sync.ts";

export interface ClientOptions {
  fetchImpl: (url: string, init?: { method?: string; headers?: Record<string, string>; body?: string }) => Promise<{
    ok: boolean;
    status: number;
    json(): Promise<any>;
  }>;
  projectId: string;
  headers?: Record<string, string>;
}

export function httpTransport(options: ClientOptions): Transport {
  const url = `/api/v1/projects/${encodeURIComponent(options.projectId)}/design`;
  const call = async (path: string, init?: { method: string; body: string }) => {
    const reply = await options.fetchImpl(url + path, {
      ...init,
      headers: { ...(init ? { "Content-Type": "application/json" } : {}), ...options.headers },
    });
    if (reply.ok) return reply.json();
    const body = await reply.json().catch(() => ({}));
    throw new ApiError(reply.status, String(body.code ?? "error"), typeof body.current === "number" ? body.current : undefined);
  };
  return {
    get: () => call("") as Promise<ServerDesign>,
    post: (body: PostBody) => call("/ops", { method: "POST", body: JSON.stringify(body) }) as Promise<PostResult>,
  };
}
