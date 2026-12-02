// Run with: node --test tests/yard/adapter.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_CHOICE, backendOf, rendererChoice } from "../../src/yard/render/adapter.ts";

test("?renderer=webgl forces the WebGL 2 path; anything else is automatic", () => {
  assert.equal(rendererChoice("?renderer=webgl"), "webgl");
  assert.equal(rendererChoice("?a=1&renderer=webgl"), "webgl");
  assert.equal(rendererChoice(""), "auto");
  assert.equal(rendererChoice("?renderer=webgpu"), "auto");
  assert.equal(rendererChoice("?renderer=bogus"), "auto");
});

test("the default choice is automatic until the M0 bake-off decides otherwise", () => {
  assert.equal(DEFAULT_CHOICE, "auto");
});

test("the backend is read from the live backend object", () => {
  assert.equal(backendOf({ backend: { isWebGPUBackend: true } }), "webgpu");
  assert.equal(backendOf({ backend: { isWebGLBackend: true } }), "webgl2");
});
