import { buildSurface, packHours, sunHours, sunInstants } from "./sunhours.ts";
import { PROTOCOL_VERSION, type KernelRequest, type KernelResponse } from "./protocol.ts";

/** The slice of MessagePort / DedicatedWorkerGlobalScope the kernel needs. */
export interface PortLike {
  onmessage: ((e: { data: unknown }) => void) | null;
  onmessageerror?: ((e: unknown) => void) | null;
  postMessage(msg: unknown, transfer?: Transferable[]): void;
}

const MAX_INSTANTS = 24 * 4 * 2;

/** Why a sunhours request cannot run, or null. Bad input must fail, not loop forever on the shared worker. */
function sunHoursProblem(req: Extract<KernelRequest, { op: "sunhours" }>): string | null {
  const g = req.grid, step = req.stepMin ?? 15;
  if (!(g?.z instanceof Float32Array)) return "sunhours needs a Float32Array grid";
  if (!Number.isInteger(g.nx) || !Number.isInteger(g.ny) || g.nx < 1 || g.ny < 1 || g.nx * g.ny !== g.z.length) return "sunhours: nx * ny must equal the height count";
  if (!(g.cell > 0) || !Number.isFinite(g.x0) || !Number.isFinite(g.yTop)) return "sunhours: the cell size must be positive";
  if (![req.lat, req.lon, req.startMs, req.endMs].every(Number.isFinite) || !(req.endMs > req.startMs)) return "sunhours: lat, lon and a forward time range are needed";
  if (!(step > 0) || (req.endMs - req.startMs) / (step * 60e3) > MAX_INSTANTS) return "sunhours: the step is not positive, or the range has too many steps";
  if (!Array.isArray(req.houses) || !Array.isArray(req.crowns)) return "sunhours: houses and crowns must be lists";
  if (req.crowns.some(c => !(c.rh > 0) || !(c.rv > 0))) return "sunhours: a crown needs positive radii";
  return null;
}

function handleChecked(req: KernelRequest): { res: KernelResponse; transfer: Transferable[] } {
  const id = typeof req?.id === "number" ? req.id : -1;
  if (req?.v !== PROTOCOL_VERSION) {
    return {
      res: {
        v: PROTOCOL_VERSION,
        id,
        ok: false,
        code: "protocol_version",
        message: `kernel speaks protocol ${PROTOCOL_VERSION}, request was ${String(req?.v)}`,
      },
      transfer: [],
    };
  }
  if (req.op === "echo") {
    if (!ArrayBuffer.isView(req.data)) {
      return {
        res: { v: PROTOCOL_VERSION, id, ok: false, code: "bad_request", message: "echo needs a typed array" },
        transfer: [],
      };
    }
    return { res: { v: PROTOCOL_VERSION, id, ok: true, data: req.data }, transfer: [req.data.buffer] };
  }
  if (req.op === "sunhours") {
    const bad = sunHoursProblem(req);
    if (bad) return { res: { v: PROTOCOL_VERSION, id, ok: false, code: "bad_request", message: bad }, transfer: [] };
    const surface = buildSurface(req.grid, req.houses);
    const hours = packHours(sunHours(req.grid, surface, req.lat, req.lon, sunInstants(req.startMs, req.endMs, req.stepMin), req.crowns, req.stepMin));
    return { res: { v: PROTOCOL_VERSION, id, ok: true, data: hours }, transfer: [hours.buffer] };
  }
  return {
    res: { v: PROTOCOL_VERSION, id, ok: false, code: "bad_request", message: "unknown op" },
    transfer: [],
  };
}

/** Never throws: any failure becomes a coded error reply so the caller's promise settles. */
export function handleKernel(req: KernelRequest): { res: KernelResponse; transfer: Transferable[] } {
  try {
    return handleChecked(req);
  } catch (e) {
    const id = typeof req?.id === "number" ? req.id : -1;
    const message = e instanceof Error ? e.message : String(e);
    return { res: { v: PROTOCOL_VERSION, id, ok: false, code: "internal", message }, transfer: [] };
  }
}

export function bindKernel(port: PortLike): void {
  port.onmessage = (e) => {
    const { res, transfer } = handleKernel(e.data as KernelRequest);
    port.postMessage(res, transfer);
  };
}
