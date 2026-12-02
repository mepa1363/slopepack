import { PROTOCOL_VERSION, type KernelRequest, type KernelResponse } from "./protocol.ts";

/** The slice of MessagePort / DedicatedWorkerGlobalScope the kernel needs. */
export interface PortLike {
  onmessage: ((e: { data: unknown }) => void) | null;
  postMessage(msg: unknown, transfer?: Transferable[]): void;
}

export function handleKernel(req: KernelRequest): { res: KernelResponse; transfer: Transferable[] } {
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
    return { res: { v: PROTOCOL_VERSION, id, ok: true, data: req.data }, transfer: [req.data.buffer] };
  }
  return {
    res: { v: PROTOCOL_VERSION, id, ok: false, code: "bad_request", message: "unknown op" },
    transfer: [],
  };
}

export function bindKernel(port: PortLike): void {
  port.onmessage = (e) => {
    const { res, transfer } = handleKernel(e.data as KernelRequest);
    port.postMessage(res, transfer);
  };
}
