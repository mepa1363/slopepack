// SURF-compare: the surface's engine calls (checks, chat status, revision, propose). Fake fetch; no network.
import test from "node:test";
import assert from "node:assert/strict";
import { activeProjectId, projectApi } from "../../src/yard/app/surfaces/compare/api.ts";

interface Call { url: string; init?: { method?: string; headers?: Record<string, string>; body?: string } }
const fake = (replies: Record<string, unknown[]>) => {
  const calls: Call[] = [];
  const left = Object.fromEntries(Object.entries(replies).map(([k, v]) => [k, [...v]]));
  const fetchImpl = async (url: string, init?: Call["init"]) => {
    calls.push({ url, init });
    const list = left[url];
    const body = list && list.length > 1 ? list.shift() : list?.[0];
    return { ok: body !== undefined, status: body !== undefined ? 200 : 404, json: async () => body };
  };
  return { calls, api: projectApi({ fetchImpl, projectId: "abc", headers: { "X-Studio-Session": "s" }, sleep: async () => {} }) };
};

test("checks is a GET of the project's checks with the session header", async () => {
  const doc = { status: "current", document: { options: [] } };
  const { calls, api } = fake({ "/api/v1/projects/abc/checks": [doc] });
  assert.deepEqual(await api.checks(), doc);
  assert.equal(calls[0]!.url, "/api/v1/projects/abc/checks");
  assert.equal(calls[0]!.init?.headers?.["X-Studio-Session"], "s");
});

test("propose posts the exact body, polls the job and returns its result", async () => {
  const result = { outcome: "proposed", text: "t", batch: { op: "batch" }, objects: [] };
  const { calls, api } = fake({
    "/api/v1/projects/abc/chat": [{ id: "J", state: "queued" }],
    "/api/v1/jobs/J": [{ id: "J", state: "queued" }, { id: "J", state: "succeeded", result }],
  });
  assert.deepEqual(await api.propose(7, "make the deck 2 feet wider", "A", true), result);
  assert.equal(calls[0]!.init?.method, "POST");
  assert.equal(calls[0]!.init?.body, '{"expected_revision":7,"message":"make the deck 2 feet wider","option":"A","acknowledged":true,"propose":true}');
  assert.equal(calls.filter((c) => c.url === "/api/v1/jobs/J").length, 2);
});

test("a failed job comes back as a problem with the server's message", async () => {
  const { api } = fake({
    "/api/v1/projects/abc/chat": [{ id: "J", state: "queued" }],
    "/api/v1/jobs/J": [{ id: "J", state: "failed", error: { message: "Chat is off." } }],
  });
  assert.deepEqual(await api.propose(1, "x", "A", true), { problem: "Chat is off." });
});

test("the active project id comes from storage; bad data gives null", () => {
  const store = (v: string | null) => ({ getItem: () => v });
  assert.equal(activeProjectId(store('{"id":"p1"}')), "p1");
  assert.equal(activeProjectId(store("{")), null);
  assert.equal(activeProjectId(store(null)), null);
});
