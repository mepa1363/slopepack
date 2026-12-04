// Run with: node --test tests/yard/viewport-labels.test.ts
// createViewport needs a GPU and a document, so this reads the module and checks the calls it makes.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const source = readFileSync(new URL("../../src/yard/app/viewport.ts", import.meta.url), "utf8");
const code = source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");

test("the viewport drives a label layer and registers context-loss recovery", () => {
  const created = code.match(/const\s+(\w+)\s*=\s*createLabelLayer\(/);
  if (created === null) throw new Error("createLabelLayer is not called");
  const name = created[1] ?? "";
  assert.notEqual(name, "");
  assert.match(code, new RegExp(`${name}\\.render\\(\\s*scene\\s*,\\s*camera\\s*\\)`));
  assert.match(code, new RegExp(`${name}\\.resize\\(\\s*canvas\\.clientWidth\\s*,\\s*canvas\\.clientHeight\\s*\\)`));
  assert.match(code, new RegExp(`${name}\\.dispose\\(\\)`));
  assert.match(code, /\.onLost\(\s*\(\s*\)\s*=>/);
  assert.match(code, /addEventListener\(\s*["']webglcontextrestored["']/);
  assert.match(code, /backend\s*===\s*["']webgpu["']/);
  assert.match(code, /createRecovery(?:<[^>]+>)?\(/);
});
