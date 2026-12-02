// Bundle budget gate for the Studio build. Sizes are raw minified bytes as Vite reports them
// (1 kB = 1000 bytes), not gzip. The ceilings live in ../bundle-budget.json.
// Usage: node scripts/check-bundle.mjs   (run after `vite build --config vite.studio.config.ts`)
import { existsSync, readFileSync, readdirSync, realpathSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

/** @typedef {{ name: string, bytes: number }} FileSize */
/** @typedef {{ name: string, prefix: string, suffix: string, maxBytes: number }} Budget */

const POLICY = "Raising a ceiling is a recorded decision: change it in viewer/bundle-budget.json " +
  "and docs/adr/0029-yard-designer-stack-and-budgets.md (decision 3) in the same PR, with the reason.";
const fmt = (n) => n.toLocaleString("en-US");

/**
 * @param {FileSize[]} files
 * @param {{ budgets: Budget[] }} budget
 */
export function evaluate(files, budget) {
  const rows = [];
  const failures = [];
  for (const b of budget.budgets) {
    const hits = files.filter(f => f.name.startsWith(b.prefix) && f.name.endsWith(b.suffix));
    if (hits.length === 0) {
      failures.push({ name: b.name, reason: `no chunk matches ${b.prefix}*${b.suffix} (renamed or not built?)` });
    } else if (hits.length > 1) {
      failures.push({
        name: b.name,
        reason: `${hits.length} chunks match ${b.prefix}*${b.suffix}: stale output (${hits.map(h => h.name).join(", ")})`,
      });
    } else {
      const [hit] = hits;
      const headroomBytes = b.maxBytes - hit.bytes;
      rows.push({ name: b.name, file: hit.name, bytes: hit.bytes, maxBytes: b.maxBytes, headroomBytes });
      if (headroomBytes < 0) {
        failures.push({ name: b.name, reason: `over the ceiling by ${fmt(-headroomBytes)} B`, overBytes: -headroomBytes });
      }
    }
  }
  const largest = files.filter(f => /\.(js|css)$/.test(f.name)).sort((a, b) => b.bytes - a.bytes).slice(0, 5);
  return { ok: failures.length === 0, rows, failures, largest };
}

/** @param {ReturnType<typeof evaluate>} result */
export function formatReport(result) {
  const lines = ["Largest chunks:", ...result.largest.map(f => `  ${f.name}  ${fmt(f.bytes)} B`), "Budgets:"];
  for (const r of result.rows) {
    const pct = (r.headroomBytes / r.maxBytes * 100).toFixed(1);
    lines.push(`${r.name}  ${fmt(r.bytes)} B / ${fmt(r.maxBytes)} B  headroom ${fmt(r.headroomBytes)} B (${pct}%)`);
  }
  for (const f of result.failures) lines.push(`FAIL ${f.name}: ${f.reason}`);
  if (!result.ok) lines.push(POLICY);
  return lines.join("\n");
}

/** Returns the process exit code. */
export function run({ root, budgetPath, log = console.log }) {
  const budget = JSON.parse(readFileSync(budgetPath, "utf8"));
  const invalid = !Array.isArray(budget.budgets) || budget.budgets.length === 0 ||
    budget.budgets.some(b => !Number.isInteger(b.maxBytes) || b.maxBytes <= 0);
  if (invalid) {
    log(`FAIL ${budgetPath}: "budgets" must be a non-empty list and every maxBytes a positive integer.`);
    return 1;
  }
  const dir = join(root, budget.dir);
  if (!existsSync(dir)) {
    log(`FAIL ${dir} does not exist: run the Studio vite build first.`);
    return 1;
  }
  const files = readdirSync(dir).map(name => ({ name, bytes: statSync(join(dir, name)).size }));
  const result = evaluate(files, budget);
  log(formatReport(result));
  return result.ok ? 0 : 1;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === realpathSync(process.argv[1])) {
  const root = fileURLToPath(new URL("..", import.meta.url));
  process.exitCode = run({ root, budgetPath: join(root, "bundle-budget.json") });
}
