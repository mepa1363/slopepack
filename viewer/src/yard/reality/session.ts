// M8-02: a reality session. It can read the design document and the terrain and can draw a splat as a
// backdrop. It has no dispatch, no op log and no write path: the returned object is exactly
// { align, show, hide, close }, and a test freezes the document and terrain to prove they are unchanged.
import type { Doc } from "../doc/document.ts";
import { fitControlPoints, type ControlPair, type Pose4, type RealityFit } from "./align.ts";

export interface SplatHandle {
  count: number;
  /** Centres in the splat's own metric Z-up frame, flat x, y, z. A Y-up or Y-down file is not converted here. */
  centres(): ArrayLike<number>;
}
/** One placement path: the pose, applied by the backend as the splat mesh transform (float64 on the CPU). */
export interface Placement { pose: Pose4 }
/** What a backend may draw into. The view owns the renderer, scene and frame loop. */
export interface BackendContext { renderer: unknown; scene: unknown; camera: unknown }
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
      const next = fitControlPoints(pairs, { survey_sigma_m, date: new Date().toISOString().slice(0, 10) });
      const loaded = await read.backend.load(file);
      handle = loaded;
      fit = next;
      return next;
    },
    async show() {
      if (!handle || !fit?.pose) throw new Error("the splat is not aligned: it cannot be shown");
      read.backend.show({ pose: fit.pose }, handle);
    },
    hide() { read.backend.hide(); },
    close() { read.backend.hide(); read.backend.dispose(); handle = null; fit = null; },
  };
}
