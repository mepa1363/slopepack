// SURF-light: the Make it real client. A fake engine and a fake pass source stand in for the server and the
// camera; the log of calls is the exact answer. Nothing here can reach a network.
import test from "node:test";
import assert from "node:assert/strict";
import { createMakeRealClient, unavailablePasses, type Call, type PassSource } from "../../src/yard/app/surfaces/light/make-real-client.ts";
import { initial, PassRefusal, priceText, reduce } from "../../src/yard/hud/make-it-real.ts";
import * as copy from "../../src/yard/hud/copy.ts";

const SHA = "a".repeat(64);
const passes: PassSource = {
  capture: async () => ({ camera: { fake: true }, rgb_png: "r", clay_png: "c", depth_f32: "d", ids_u32: "i", objects: [] }),
};

function fakeEngine(status: Record<string, unknown>, job: Record<string, unknown> = { state: "succeeded", result: { image: `images/${"b".repeat(64)}.png`, role: "illustrative" } }) {
  const log: string[] = [];
  const bodies: Record<string, unknown[]> = {};
  const call: Call = async (method, path, body) => {
    log.push(`${method} ${path}`);
    (bodies[path] ??= []).push(body);
    if (path === "make-real") return status;
    if (path === "") return { revision: 7 };
    if (path === "make-real/prepare") return { request_sha256: SHA, price_microusd: 50_000, pictures_left: 9, available: true, reason: null };
    if (path === "make-real/run") return { id: "j1", state: "queued" };
    if (path === "jobs") return [{ id: "j1", kind: "make_real", ...job }];
    throw new Error(`unexpected ${method} ${path}`);
  };
  return { call, log, bodies };
}
const ok = { available: true, pictures_left: 9, price_microusd: 50_000 };

test("ask prepares the request and returns the price the dialog shows", async () => {
  const e = fakeEngine(ok);
  const client = createMakeRealClient({ call: e.call, passes, option: "A" });
  const r = await client.ask(0);
  assert.ok(r.ok);
  assert.deepEqual(r.ok && r.info, { requestSha256: SHA, priceMicrousd: 50_000, picturesLeft: 9 });
  assert.equal(priceText(50_000), "$0.05");
  assert.deepEqual(reduce(initial, { type: "open", info: r.ok ? r.info : (null as never) }).name, "confirm");
  assert.deepEqual(e.log, ["GET make-real", "GET ", "POST make-real/prepare"]);
  assert.deepEqual((e.bodies["make-real/prepare"]![0] as { expected_revision: number; sample: number; option: string }).expected_revision, 7);
});

test("no pictures left: refused after one status call, with nothing prepared or run", async () => {
  const e = fakeEngine({ ...ok, pictures_left: 0 });
  const r = await createMakeRealClient({ call: e.call, passes, option: "A" }).ask(0);
  assert.deepEqual(r, { ok: false, reason: copy.makeRealNoPictures });
  assert.deepEqual(e.log, ["GET make-real"]);
});

test("the engine says Make it real is off: its reason is shown and nothing else is called", async () => {
  const e = fakeEngine({ available: false, reason: "Make it real is off: set KEY.", pictures_left: 9, price_microusd: 50_000 });
  const r = await createMakeRealClient({ call: e.call, passes, option: "A" }).ask(0);
  assert.deepEqual(r, { ok: false, reason: "Make it real is off: set KEY." });
  assert.deepEqual(e.log, ["GET make-real"]);
});

test("without picture passes the request never leaves the browser", async () => {
  const e = fakeEngine(ok);
  const r = await createMakeRealClient({ call: e.call, passes: unavailablePasses, option: "A" }).ask(0);
  assert.deepEqual(r, { ok: false, reason: copy.makeRealNoPasses });
  assert.deepEqual(e.log, ["GET make-real"]);
});

test("Try another picture prepares again with the next sample", async () => {
  const e = fakeEngine(ok);
  const client = createMakeRealClient({ call: e.call, passes, option: "A" });
  await client.ask(0);
  await client.ask(1);
  const sent = e.bodies["make-real/prepare"]!.map((b) => (b as { sample: number }).sample);
  assert.deepEqual(sent, [0, 1]);
});

test("make runs once with consent and returns the picture, labelled illustrative", async () => {
  const e = fakeEngine(ok);
  const client = createMakeRealClient({ call: e.call, passes, option: "A", pollMs: 0 });
  const info = { requestSha256: SHA, priceMicrousd: 50_000, picturesLeft: 9 };
  const r = await client.make(info);
  assert.deepEqual(r, { ok: true, image: `make-real/images/${"b".repeat(64)}.png` });
  assert.deepEqual(e.bodies["make-real/run"]![0], { expected_revision: 7, request_sha256: SHA, acknowledged: true });
});

test("a picture whose record is not illustrative is refused", async () => {
  const e = fakeEngine(ok, { state: "succeeded", result: { image: `images/${"b".repeat(64)}.png`, role: "concept" } });
  const r = await createMakeRealClient({ call: e.call, passes, option: "A", pollMs: 0 })
    .make({ requestSha256: SHA, priceMicrousd: 50_000, picturesLeft: 9 });
  assert.deepEqual(r, { ok: false, reason: copy.makeRealNotIllustrative });
});

test("a failed job shows the engine's message", async () => {
  const e = fakeEngine(ok, { state: "failed", error: { message: "This project has no pictures left. Nothing was sent." } });
  const r = await createMakeRealClient({ call: e.call, passes, option: "A", pollMs: 0 })
    .make({ requestSha256: SHA, priceMicrousd: 50_000, picturesLeft: 0 });
  assert.deepEqual(r, { ok: false, reason: "This project has no pictures left. Nothing was sent." });
});

// The panel resets to idle before every ask: an error, done or stale confirm state has no arrow to a new confirm.
test("after a failure or a picture, Ask resets to idle and the new request reaches confirm", () => {
  const first = { requestSha256: SHA, priceMicrousd: 50_000, picturesLeft: 9 };
  const second = { requestSha256: "c".repeat(64), priceMicrousd: 50_000, picturesLeft: 8 };
  let s = reduce(initial, { type: "open", info: first });
  s = reduce(reduce(s, { type: "start" }), { type: "fail", reason: "x" });
  assert.equal(reduce(s, { type: "open", info: second }), s); // no arrow: the bug a reset avoids
  s = reduce(s, { type: "optionChanged" });
  assert.deepEqual(reduce(s, { type: "open", info: second }), { name: "confirm", info: second });
  let d = reduce(reduce(reduce(initial, { type: "open", info: first }), { type: "start" }), { type: "result", image: "i" });
  d = reduce(d, { type: "optionChanged" });
  assert.deepEqual(reduce(d, { type: "open", info: second }), { name: "confirm", info: second });
});

test("a failure after the run was accepted does not claim nothing was sent", async () => {
  const e = fakeEngine(ok, { state: "succeeded", result: { image: "not-a-path", role: "illustrative" } });
  const r = await createMakeRealClient({ call: e.call, passes, option: "A", pollMs: 0 }).make({ requestSha256: SHA, priceMicrousd: 50_000, picturesLeft: 9 });
  assert.deepEqual(r, { ok: false, reason: copy.makeRealFailedAfterSend });
});

test("a pass refusal's own reason is shown and nothing is prepared or sent", async () => {
  const e = fakeEngine(ok);
  const refusing: PassSource = { capture: () => Promise.reject(new PassRefusal("x")) };
  const r = await createMakeRealClient({ call: e.call, passes: refusing, option: "A" }).ask(0);
  assert.deepEqual(r, { ok: false, reason: "x" });
  assert.deepEqual(e.log, ["GET make-real"]);
});

test("the option is read when the question is asked", async () => {
  const e = fakeEngine(ok);
  let active = "A";
  const client = createMakeRealClient({ call: e.call, passes, option: () => active });
  active = "B";
  await client.ask(0);
  assert.equal((e.bodies["make-real/prepare"]![0] as { option: string }).option, "B");
});

test("an empty option is refused before anything is captured or prepared", async () => {
  const e = fakeEngine(ok);
  const r = await createMakeRealClient({ call: e.call, passes, option: () => "" }).ask(0);
  assert.deepEqual(r, { ok: false, reason: copy.makeRealNoObjectsInView });
  assert.deepEqual(e.log, ["GET make-real"]);
});
