// Bundle budget gate: exact answers on fixed file lists. Plain node, no browser, no build needed.
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { evaluate, formatReport, run } from "../scripts/check-bundle.mjs";

const budget = {
  budgets: [{ name: "three", prefix: "three-", suffix: ".js", maxBytes: 540000 }],
};
const files = (threeBytes, extra = []) => [
  { name: "three-DjoTA5fi.js", bytes: threeBytes },
  { name: "studio-B1D_FTxV.js", bytes: 81338 },
  { name: "scene3d-DDyjzkzU.js", bytes: 15973 },
  { name: "studio-C8XIhoz0.css", bytes: 19664 },
  ...extra,
];

test("passes under the ceiling and reports exact headroom", () => {
  const result = evaluate(files(532565), budget);
  assert.equal(result.ok, true);
  assert.deepEqual(result.rows[0], {
    name: "three", file: "three-DjoTA5fi.js", bytes: 532565, maxBytes: 540000, headroomBytes: 7435,
  });
  assert.deepEqual(result.largest.slice(0, 3).map(f => f.name),
    ["three-DjoTA5fi.js", "studio-B1D_FTxV.js", "studio-C8XIhoz0.css"]);
  assert.match(formatReport(result),
    /three {2}532,565 B \/ 540,000 B {2}headroom 7,435 B \(1\.4%\)/);
});

test("the ceiling is inclusive", () => {
  const result = evaluate(files(540000), budget);
  assert.equal(result.ok, true);
  assert.equal(result.rows[0].headroomBytes, 0);
});

test("one byte over fails and names the policy", () => {
  const result = evaluate(files(540001), budget);
  assert.equal(result.ok, false);
  assert.equal(result.failures[0].overBytes, 1);
  const text = formatReport(result);
  assert.match(text, /recorded decision/);
  assert.match(text, /bundle-budget\.json/);
});

test("a budget that matches no chunk fails (a rename must not slip past)", () => {
  const result = evaluate(files(1).slice(1), budget);
  assert.equal(result.ok, false);
  assert.match(result.failures[0].reason, /no chunk matches/);
});

test("two matching chunks fail as stale output", () => {
  const result = evaluate(files(532565, [{ name: "three-OLD.js", bytes: 10 }]), budget);
  assert.equal(result.ok, false);
  assert.match(result.failures[0].reason, /stale/);
});

test("run reads a directory and returns the exit code", () => {
  const dir = mkdtempSync(join(tmpdir(), "bundle-"));
  try {
    mkdirSync(join(dir, "assets"));
    writeFileSync(join(dir, "assets", "three-x.js"), "0123456789");
    const budgetPath = join(dir, "budget.json");
    const write = (budgets) => writeFileSync(budgetPath, JSON.stringify({ dir: "assets", budgets }));
    const entry = (maxBytes) => ({ name: "three", prefix: "three-", suffix: ".js", maxBytes });
    const exit = (root = dir) => run({ root, budgetPath, log: () => {} });
    write([entry(10)]);
    assert.equal(exit(), 0);
    write([entry(9)]);
    assert.equal(exit(), 1);
    assert.equal(exit(join(dir, "missing")), 1);
    write([entry("540000")]);
    assert.equal(exit(), 1);
    write([]);
    assert.equal(exit(), 1);
  } finally {
    rmSync(dir, { recursive: true });
  }
});
