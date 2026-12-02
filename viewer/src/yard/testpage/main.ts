// Test-only page for the Yard Designer pixel and layout tests (tests/viewer/yardtest.py).
// `?case=<name>` loads src/yard/testpage/cases/<name>.ts, which exports `run(ctx)`. The page reports
// window.__yardtest = {ready, backend, error, ...result}; it decides nothing itself.
import { createRenderer, rendererChoice } from "../render/adapter";
import type { RenderAdapter } from "../render/adapter";

export interface CaseContext {
  canvas: HTMLCanvasElement;
  adapter: RenderAdapter;
  search: URLSearchParams;
}
export type CaseResult = Record<string, unknown>;
type CaseModule = { run(ctx: CaseContext): Promise<CaseResult> | CaseResult };

const cases = import.meta.glob<CaseModule>("./cases/*.ts");
const out = ((window as unknown as { __yardtest: Record<string, unknown> }).__yardtest = { ready: false });

async function main(): Promise<void> {
  const search = new URLSearchParams(location.search);
  const name = search.get("case") ?? "smoke";
  const load = cases[`./cases/${name}.ts`];
  if (!load) throw new Error(`no test case named ${name}`);
  const canvas = document.getElementById("c") as HTMLCanvasElement;
  const width = Number(search.get("w") ?? canvas.width), height = Number(search.get("h") ?? canvas.height);
  canvas.width = width; canvas.height = height;
  const adapter = await createRenderer(canvas, { choice: rendererChoice(location.search), antialias: false, maxPixelRatio: 1 });
  adapter.setPixelRatio(1);
  adapter.setSize(width, height);
  const mod = await load();
  const result = await mod.run({ canvas, adapter, search });
  Object.assign(out, { ready: true, backend: adapter.backend, ...result });
}

main().catch(error => Object.assign(out, { error: String(error) }));
