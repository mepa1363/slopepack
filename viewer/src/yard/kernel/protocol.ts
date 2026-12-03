// Versioned request/response protocol between the page and kernel.worker.ts.
// Buffers are always transferred, never copied (spec §11).
import type { HeightArray } from "./raster.ts";
import type { Crown, House, SunGrid } from "./sunhours.ts";

export const PROTOCOL_VERSION = 1;

export interface SunHoursParams {
  grid: SunGrid; houses: House[]; crowns: Crown[]; lat: number; lon: number; startMs: number; endMs: number; stepMin?: number;
}
export type KernelRequest =
  | { v: number; id: number; op: "echo"; data: HeightArray }
  | ({ v: number; id: number; op: "sunhours" } & SunHoursParams);

export type KernelErrorCode = "protocol_version" | "bad_request" | "internal";

export type KernelResponse =
  | { v: number; id: number; ok: true; data: HeightArray }
  | { v: number; id: number; ok: false; code: KernelErrorCode; message: string };
