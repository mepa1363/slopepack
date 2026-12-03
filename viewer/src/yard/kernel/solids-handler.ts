// Versioned request/response protocol between the page and solids.worker.ts, like handler.ts for the
// grading kernel. Mesh buffers are transferred, never copied. A reply is always sent: any failure becomes
// a coded error so the caller's promise settles.
import { stepsSolid, wallMesh, type SolidInfo, type SolidMesh, type StepsInput } from "./solids.ts";
import type { PortLike } from "./handler.ts";

export const SOLIDS_PROTOCOL_VERSION = 1;

export type SolidsRequest =
  | { v: number; id: number; op: "wall"; length: number; thickness: number; height: number }
  | { v: number; id: number; op: "steps"; steps: StepsInput };

export type SolidsErrorCode = "protocol_version" | "bad_request" | "internal";

export type SolidsResponse =
  | { v: number; id: number; ok: true; info: SolidInfo; mesh: Pick<SolidMesh, "positions" | "indices"> | null }
  | { v: number; id: number; ok: false; code: SolidsErrorCode; message: string };

const fail = (id: number, code: SolidsErrorCode, message: string) => ({
  res: { v: SOLIDS_PROTOCOL_VERSION, id, ok: false, code, message } as SolidsResponse,
  transfer: [] as Transferable[],
});

export async function handleSolids(req: SolidsRequest): Promise<{ res: SolidsResponse; transfer: Transferable[] }> {
  const id = typeof req?.id === "number" ? req.id : -1;
  if (req?.v !== SOLIDS_PROTOCOL_VERSION)
    return fail(id, "protocol_version", `solids speak protocol ${SOLIDS_PROTOCOL_VERSION}, request was ${String(req?.v)}`);
  try {
    if (req.op === "wall") {
      for (const k of ["length", "thickness", "height"] as const)
        if (!(Number.isFinite(req[k]) && req[k] > 0)) return fail(id, "bad_request", `${k} must be a number above 0`);
      const m = await wallMesh(req.length, req.thickness, req.height);
      return {
        res: { v: SOLIDS_PROTOCOL_VERSION, id, ok: true, info: m.info, mesh: { positions: m.positions, indices: m.indices } },
        transfer: [m.positions.buffer, m.indices.buffer],
      };
    }
    if (req.op === "steps") {
      const s = req.steps;
      if (!s || ![s.riser_m, s.tread_m, s.width_m].every((v) => Number.isFinite(v) && v > 0) || !Number.isInteger(s.risers) || s.risers < 2)
        return fail(id, "bad_request", "steps need 2+ whole risers and sizes above 0");
      const info = await stepsSolid(req.steps);
      return { res: { v: SOLIDS_PROTOCOL_VERSION, id, ok: true, info, mesh: null }, transfer: [] };
    }
    return fail(id, "bad_request", "unknown op");
  } catch (e) {
    return fail(id, "internal", e instanceof Error ? e.message : String(e));
  }
}

export function bindSolids(port: PortLike): void {
  port.onmessage = async (e) => {
    const { res, transfer } = await handleSolids(e.data as SolidsRequest);
    try {
      port.postMessage(res, transfer);
    } catch (err) {
      const id = typeof res.id === "number" ? res.id : -1;
      port.postMessage(fail(id, "internal", err instanceof Error ? err.message : String(err)).res); // e.g. a DataCloneError
    }
  };
}
