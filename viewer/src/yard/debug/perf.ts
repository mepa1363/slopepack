// Dev-only perf tooling behind `?debug=perf` (plan M0-07, ADR 0029): stats-gl (frame time, GPU time)
// and the three.js Inspector. Only ever reached through a dynamic import guarded by
// `import.meta.env.DEV`, so a production build drops this module and both libraries.
import Stats from "stats-gl";
import { Inspector } from "three/examples/jsm/inspector/Inspector.js";
import type { WebGPURenderer } from "three/webgpu";

export const DEBUG_PERF_TAG = "slopepack-debug-perf";

let inspector: Inspector | null = null;

/** Set as `renderer.inspector` before `init()`. */
export function createInspector(): Inspector {
  inspector = new Inspector();
  return inspector;
}

export interface PerfHooks {
  /** Call right after each render: stats-gl times the render between its own resets. */
  update(): void;
  /** After a context restore: point stats-gl at the new renderer. The Inspector is not carried over. */
  rebind(renderer: WebGPURenderer): Promise<void>;
  dispose(): void;
}

export async function attachStats(container: HTMLElement, renderer: WebGPURenderer): Promise<PerfHooks> {
  const stats = new Stats({ trackGPU: true, minimal: false });
  stats.dom.dataset.debug = DEBUG_PERF_TAG;
  stats.dom.style.cssText += ";position:absolute;right:8px;bottom:8px;left:auto;top:auto;z-index:3";
  await stats.init(renderer);
  container.append(stats.dom);
  return {
    update: () => stats.update(),
    rebind: renderer => stats.init(renderer),
    dispose() {
      stats.dispose();
      stats.dom.remove();
      // The only full teardown (restores three's console hook); the typings do not allow null.
      (inspector as unknown as { setRenderer(renderer: null): void } | null)?.setRenderer(null);
      inspector = null;
    },
  };
}
