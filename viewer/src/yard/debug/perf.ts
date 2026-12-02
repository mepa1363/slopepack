// Dev-only perf tooling behind `?debug=perf` (plan M0-07, ADR 0029): stats-gl (frame time, GPU time)
// and the three.js Inspector. Only ever reached through a dynamic import guarded by
// `import.meta.env.DEV`, so a production build drops this module and both libraries.
import Stats from "stats-gl";
import { Inspector } from "three/examples/jsm/inspector/Inspector.js";
import type { WebGPURenderer } from "three/webgpu";

export const DEBUG_PERF_TAG = "slopepack-debug-perf";

/** Set as `renderer.inspector` before `init()`. */
export function createInspector(): Inspector {
  return new Inspector();
}

export interface PerfHooks {
  update(): void;
  dispose(): void;
}

export async function attachStats(container: HTMLElement, renderer: WebGPURenderer): Promise<PerfHooks> {
  const stats = new Stats({ trackGPU: true, minimal: false });
  stats.dom.dataset.debug = DEBUG_PERF_TAG;
  stats.dom.style.cssText += ";position:absolute;right:8px;bottom:8px;left:auto;top:auto;z-index:3";
  await stats.init(renderer);
  container.append(stats.dom);
  return { update: () => stats.update(), dispose: () => stats.dom.remove() };
}
