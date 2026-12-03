import test from "node:test";
import assert from "node:assert/strict";
import { resolveBackend } from "../../src/yard/reality/loader.ts";

test("no Spark module gives unknown with a reason, not a fallback", async () => {
  const result = await resolveBackend({});
  assert.equal(result.status, "unknown");
  assert.match(result.status === "unknown" ? result.reason : "", /not installed/);
});

test("a backend that throws on start is unknown, with the message", async () => {
  const result = await resolveBackend({ "./spark-backend.ts": async () => ({ createBackend: () => { throw new Error("no WebGL 2"); } }) });
  assert.equal(result.status, "unknown");
  assert.match(result.status === "unknown" ? result.reason : "", /no WebGL 2/);
});
