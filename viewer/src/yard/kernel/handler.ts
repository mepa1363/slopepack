import { buildSurface, sunHours, sunInstants } from "./sunhours.ts";
import { PROTOCOL_VERSION, type KernelRequest, type KernelResponse } from "./protocol.ts";

/** The slice of MessagePort / DedicatedWorkerGlobalScope the kernel needs. */
export interface PortLike {
  onmessage: ((e: { data: unknown }) => void) | null;
  onmessageerror?: ((e: unknown) => void) | null;
  postMessage(msg: unknown, transfer?: Transferable[]): void;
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
    if (!(req.grid?.z instanceof Float32Array)) {
      return {
        res: { v: PROTOCOL_VERSION, id, ok: false, code: "bad_request", message: "sunhours needs a Float32Array grid" },
        transfer: [],
      };
    }
    const surface = buildSurface(req.grid, req.houses);
    const hours = sunHours(req.grid, surface, req.lat, req.lon, sunInstants(req.startMs, req.endMs, req.stepMin), req.crowns, req.stepMin);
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
