// M8-02: a reality session. It can read the design document and the terrain and can draw a splat as a
// backdrop. It has no dispatch, no op log and no write path: the returned object is exactly
// { align, show, hide, close }, and a test freezes the document and terrain to prove they are unchanged.
import type { Doc } from "../doc/document.ts";
import { fitControlPoints, type ControlPair, type Pose4, type RealityFit } from "./align.ts";
import { localCentres } from "./frame.ts";

export interface SplatHandle {
  count: number;
  /** Centres in the splat's own metric Z-up frame, flat x, y, z. */
  centres(): ArrayLike<number>;
}
export interface Placement { pose: Pose4; centres: Float32Array }
export interface SplatBackend {
  readonly name: string;
  load(file: Uint8Array | ArrayBuffer): Promise<SplatHandle>;
  show(placement: Placement, handle: SplatHandle): void;
  hide(): void;
  dispose(): void;
}
export interface RealitySession {
  align(input: { file: Uint8Array | ArrayBuffer; pairs: readonly ControlPair[]; survey_sigma_m: number }): Promise<RealityFit>;
  show(): Promise<void>;
  hide(): void;
  close(): void;
}

export function openRealitySession(read: {
  doc: Readonly<Doc>; terrain: Readonly<{ heights: Readonly<Float32Array> }>; backend: SplatBackend;
}): RealitySession {
  let handle: SplatHandle | null = null;
  let fit: RealityFit | null = null;
  return {
    async align({ file, pairs, survey_sigma_m }) {
      handle = await read.backend.load(file);
      fit = fitControlPoints(pairs, { survey_sigma_m });
      return fit;
    },
    async show() {
      if (!handle || !fit?.pose) throw new Error("the splat is not aligned: it cannot be shown");
      read.backend.show({ pose: fit.pose, centres: localCentres(handle.centres(), fit.pose) }, handle);
    },
    hide() { read.backend.hide(); },
    close() { read.backend.hide(); read.backend.dispose(); handle = null; fit = null; },
  };
}
