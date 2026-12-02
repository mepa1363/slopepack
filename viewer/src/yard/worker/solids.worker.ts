// Binding only: the page posts wall/steps sizes, the worker answers with SolidInfo. The message
// protocol (versioned, like kernel.worker.ts) is wired with the scene in M3-06's page half.
import { stepsSolid, wallSolid, type StepsInput } from "../kernel/solids.ts";

type Req = { id: number; op: "wall"; length: number; thickness: number; height: number } | { id: number; op: "steps"; steps: StepsInput };

self.onmessage = async (e: MessageEvent<Req>) => {
  const r = e.data;
  try {
    const info = r.op === "wall" ? await wallSolid(r.length, r.thickness, r.height) : await stepsSolid(r.steps);
    self.postMessage({ id: r.id, ok: true, info });
  } catch (err) {
    self.postMessage({ id: r.id, ok: false, message: err instanceof Error ? err.message : String(err) });
  }
};
