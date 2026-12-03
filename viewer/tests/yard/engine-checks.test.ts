// Run with: node --test tests/yard/engine-checks.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { checksApi } from "../../src/yard/engine/checks.ts";

function fake(replies: any[]) {
  const calls: { url: string; method: string; body: unknown }[] = [];
  const fetchImpl = async (url: string, init?: any) => {
    calls.push({ url, method: init?.method ?? "GET", body: init?.body ? JSON.parse(init.body) : undefined });
    const r = replies.shift();
    return { ok: r.ok ?? true, status: r.status ?? 200, json: async () => r.body };
  };
  return { calls, api: checksApi({ fetchImpl, projectId: "p 1", sleep: async () => {} }) };
}

test("runCheck posts the check job for the revision, then polls the job until it succeeds", async () => {
  const { calls, api } = fake([{ body: { id: "j1", state: "queued" } }, { body: { id: "j1", state: "running" } }, { body: { id: "j1", state: "succeeded" } }]);
  await api.runCheck(7);
  assert.deepEqual(calls.map((c) => [c.method, c.url]), [
    ["POST", "/api/v1/projects/p%201/jobs"], ["GET", "/api/v1/jobs/j1"], ["GET", "/api/v1/jobs/j1"],
  ]);
  assert.deepEqual(calls[0]!.body, { job: { kind: "check", expected_revision: 7 } });
});

test("a failed job throws the engine's message unchanged", async () => {
  const { api } = fake([{ body: { id: "j", state: "failed", error: { message: "The pad reaches outside the parcel." } } }]);
  const error = await api.runCheck(1).then(() => null, (e: unknown) => e);
  assert.equal((error as Error).message, "The pad reaches outside the parcel.");
});

test("revision reads GET /design; checks reads GET /checks", async () => {
  const { calls, api } = fake([{ body: { revision: 12 } }, { body: { status: "missing", document: null } }]);
  assert.equal(await api.revision(), 12);
  assert.deepEqual(await api.checks(), { status: "missing", document: null });
  assert.deepEqual(calls.map((c) => c.url), ["/api/v1/projects/p%201/design", "/api/v1/projects/p%201/checks"]);
});
