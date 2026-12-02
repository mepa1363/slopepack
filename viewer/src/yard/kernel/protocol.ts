// Versioned request/response protocol between the page and kernel.worker.ts.
// Buffers are always transferred, never copied (spec §11).
import type { HeightArray } from "./raster.ts";

export const PROTOCOL_VERSION = 1;

export type KernelRequest = { v: number; id: number; op: "echo"; data: HeightArray };

export type KernelErrorCode = "protocol_version" | "bad_request" | "internal";

export type KernelResponse =
  | { v: number; id: number; ok: true; data: HeightArray }
  | { v: number; id: number; ok: false; code: KernelErrorCode; message: string };
