// The Paint surface's working state, shared by its tools, scene layer and panel. Plain TypeScript (no
// Solid, no three.js). One per store: the router hands tools only `{store, host}`, so the ground the
// scene layer and panel receive is kept here for them.
import type { Point } from "../../../../pack.ts";
import type { PaintClass } from "../../../catalog/kinds.ts";
import type { DrawPreview } from "../../../interact/freehand.ts";
import type { Store } from "../../store.ts";
import { BRUSH_RADII, DEFAULT_RADIUS_M } from "./brush.ts";
import type { PaintGround } from "./ground.ts";

export interface Review { stroke: Point[]; preview: DrawPreview | null; cleanup: boolean; busy: boolean; token: number }

export interface PaintSession {
  brushClass: PaintClass;
  radiusM: number;
  ground: PaintGround | null;
  review: Readonly<Review> | null;
  /** Counts every review request of this session, so an old answer can never pass for the newest. */
  reviewSeq: number;
  /** The engine client for this session (project, headers and revision belong to one app mount). */
  client: { request(body: import("./preview.ts").PreviewRequest): Promise<DrawPreview> } | null;
  /** Words for the owner (a refusal, a hint); null when there is none. */
  message: string | null;
  subscribe(listener: () => void): () => void;
  notify(): void;
  stepRadius(direction: 1 | -1): void;
}

const sessions = new WeakMap<Store, PaintSession>();

export function sessionOf(store: Store): PaintSession {
  let session = sessions.get(store);
  if (session) return session;
  const listeners = new Set<() => void>();
  session = {
    brushClass: "lawn", radiusM: DEFAULT_RADIUS_M, ground: null, review: null, reviewSeq: 0, client: null, message: null,
    subscribe(listener) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    notify() { for (const listener of [...listeners]) listener(); },
    stepRadius(direction) {
      const at = BRUSH_RADII.findIndex((r) => r === this.radiusM);
      this.radiusM = BRUSH_RADII[Math.min(BRUSH_RADII.length - 1, Math.max(0, at + direction))]!;
      this.notify();
    },
  };
  sessions.set(store, session);
  return session;
}
