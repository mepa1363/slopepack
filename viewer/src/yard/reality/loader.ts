// M8-02: finds the Spark backend without a static import, so nothing here pulls Spark into a bundle that
// does not ask for it. `view.ts` passes `import.meta.glob("./spark-backend.ts")`; with the file absent
// (Spark not installed) the glob is empty and the answer is `unknown` with a reason, never a fallback guess.
import type { BackendContext, SplatBackend } from "./session.ts";

export interface BackendModule { createBackend: (context: BackendContext) => SplatBackend | Promise<SplatBackend> }
export type BackendModules = Record<string, () => Promise<BackendModule>>;
export type BackendResult = { status: "ready"; backend: SplatBackend } | { status: "unknown"; reason: string };

export async function resolveBackend(modules: BackendModules, context: BackendContext = { renderer: null, scene: null, camera: null }): Promise<BackendResult> {
  const load = Object.values(modules)[0];
  if (!load) return { status: "unknown", reason: "Spark 2 is not installed in this build, so splats cannot be drawn." };
  try {
    return { status: "ready", backend: await (await load()).createBackend(context) };
  } catch (error) {
    return { status: "unknown", reason: `Spark 2 failed to start: ${(error as Error).message}` };
  }
}
