import type { PortLike } from "./handler.ts";
import { PROTOCOL_VERSION, type KernelErrorCode, type KernelResponse } from "./protocol.ts";
import type { HeightArray } from "./raster.ts";

export class KernelError extends Error {
  readonly code: KernelErrorCode;
  constructor(code: KernelErrorCode, message: string) {
    super(message);
    this.code = code;
  }
}

type Pending = { resolve: (d: HeightArray) => void; reject: (e: Error) => void };

export class KernelClient {
  private next = 1;
  private pending = new Map<number, Pending>();
  private port: PortLike;

  constructor(port: PortLike) {
    this.port = port;
    port.onmessage = (e) => {
      const res = e.data as KernelResponse;
      const p = this.pending.get(res.id);
      if (!p) return;
      this.pending.delete(res.id);
      if (res.ok) p.resolve(res.data);
      else p.reject(new KernelError(res.code, res.message));
    };
  }

  /** Sends `data` to the worker and back. The input buffer is transferred, so it is detached here. */
  echo(data: HeightArray): Promise<HeightArray> {
    return new Promise((resolve, reject) => {
      const id = this.next++;
      this.pending.set(id, { resolve, reject });
      this.port.postMessage({ v: PROTOCOL_VERSION, id, op: "echo", data }, [data.buffer]);
    });
  }
}
