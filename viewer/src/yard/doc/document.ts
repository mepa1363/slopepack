// The client mirror of Draft v3 (spec 3.2). The document is plain JSON data, so TypeScript and
// Python build the same bytes (see canonical.ts). No three.js and no DOM here.
import type { Draft } from "../../studio/types.ts";
import type { DesignOp } from "./ops.ts";

export type Doc = Draft;
export type { DesignOp };

export type OpCode =
  | "unknown_id" | "removed_id" | "id_reused" | "no_option" | "not_a_param" | "missing_geometry"
  | "ungrounded_number" | "not_supported" | "not_implemented" | "bed_in_use" | "invalid";

/** An op that cannot be applied. The document is left unchanged. */
export class OpRefused extends Error {
  readonly code: OpCode;
  constructor(code: OpCode, message: string) {
    super(message);
    this.code = code;
  }
}

/** An empty Draft v3 with the given options. */
export function emptyDoc(options: Doc["options"] = { A: "Option A" }): Doc {
  return {
    version: 3, units: "m", crs: "EPSG:2955", vertical_datum: "CGVD2013", options,
    features: [], objects: [], stamps: [], brushes: [], plants: [], paint: null, tombstones: [],
  };
}

/** The ids of every live item. */
export function liveIds(doc: Doc): Set<string> {
  return new Set([...doc.features, ...doc.objects, ...doc.stamps, ...doc.brushes, ...doc.plants].map((item) => item.id));
}
