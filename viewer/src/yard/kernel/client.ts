import type { PortLike } from "./handler.ts";
import { PROTOCOL_VERSION, type KernelErrorCode, type KernelResponse, type SunHoursParams } from "./protocol.ts";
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
    port.onmessageerror = () => this.rejectAll(new KernelError("internal", "message could not be decoded"));
    port.onmessage = (e) => {
      const res = e.data as KernelResponse;
      const p = this.pending.get(res.id);
      if (!p) return;
      this.pending.delete(res.id);
      if (res.ok) p.resolve(res.data);
      else p.reject(new KernelError(res.code, res.message));
    };
  }

  /** Rejects every waiting request, e.g. when the worker dies. */
  rejectAll(err: Error): void {
    for (const p of this.pending.values()) p.reject(err);
    this.pending.clear();
  }

  /** Sends `data` to the worker and back. The input buffer is transferred, so it is detached here;
   * a subarray view detaches its whole underlying buffer. */
  echo(data: HeightArray): Promise<HeightArray> {
    return new Promise((resolve, reject) => {
      const id = this.next++;
      this.port.postMessage({ v: PROTOCOL_VERSION, id, op: "echo", data }, [data.buffer]);
      this.pending.set(id, { resolve, reject });
    });
  }

  /**
   * Sun-hours low and high for each cell (M4-10), packed low then high (`unpackHours`). The heights are
   * COPIED and the copy is transferred: the caller's terrain buffer is never detached.
   */
  sunHours(p: SunHoursParams): Promise<HeightArray> {
    return new Promise((resolve, reject) => {
      const id = this.next++;
      const grid = { ...p.grid, z: p.grid.z.slice() };
      this.port.postMessage({ v: PROTOCOL_VERSION, id, op: "sunhours", ...p, grid }, [grid.z.buffer]);
      this.pending.set(id, { resolve, reject });
    });
  }
}
