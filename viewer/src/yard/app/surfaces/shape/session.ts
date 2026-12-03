// The Shape surface's working state, shared by its tools, scene layer and panel. Plain TypeScript.
// One per store (the router hands tools only `{store, host}`).
import type { OptionCheck } from "../../../../pack.ts";
import type { Doc } from "../../../doc/document.ts";
import type { ChecksReply } from "../../../engine/checks.ts";
import type { GradePreview } from "../../../kernel/preview.ts";
import type { Pt } from "../../../interact/shape.ts";
import type { Store } from "../../store.ts";
import type { Ground } from "../../surface.ts";

export const BRUSH_RADII = [0.5, 1, 2, 4] as const;
export const BRUSH_STRENGTHS = [0.1, 0.3, 0.5] as const;
export const DEFAULT_RADIUS_M = 1.0;
export const DEFAULT_STRENGTH_M = 0.3;

export type Overlay = "none" | "slope" | "cutfill";
/** A change shown on the ghost before it reaches the document: a level being dragged. */
export interface Override { id: string; level: number }

export interface ShapeSession {
  brush: { mode: "raise" | "lower"; radius: number; strength: number; touched: { radius: boolean; strength: boolean } };
  overlay: Overlay;
  contours: boolean;
  flow: boolean;
  override: Override | null;
  /** The corners of the outline being drawn (projected metres), or null. */
  pending: Pt[] | null;
  preview: GradePreview | null;
  engine: { reply: ChecksReply | null; checkedDoc: Doc | null; checkedRevision: number | null; running: boolean; error: string | null };
  ground: Ground | null;
  message: string | null;
  /** Set by the scene layer: draw the newest state on the next frame. */
  onRequest: (() => void) | null;
  requestPreview(): void;
  subscribe(listener: () => void): () => void;
  notify(): void;
}

const sessions = new WeakMap<Store, ShapeSession>();

export function sessionOf(store: Store): ShapeSession {
  let session = sessions.get(store);
  if (session) return session;
  const listeners = new Set<() => void>();
  session = {
    brush: { mode: "raise", radius: DEFAULT_RADIUS_M, strength: DEFAULT_STRENGTH_M, touched: { radius: false, strength: false } },
    overlay: "none", contours: false, flow: false, override: null, pending: null, preview: null,
    engine: { reply: null, checkedDoc: null, checkedRevision: null, running: false, error: null },
    ground: null, message: null, onRequest: null,
    requestPreview() { this.onRequest?.(); },
    subscribe(listener) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    notify() { for (const listener of [...listeners]) listener(); },
  };
  sessions.set(store, session);
  return session;
}

/** The engine's numbers for the active option, only when they are current: the check ran on this very document, it is saved and the engine says "current". */
export function currentEngine(store: Store, session: ShapeSession): OptionCheck | null {
  const { reply, checkedDoc, checkedRevision } = session.engine;
  const { doc, active, saveStatus } = store.state;
  if (!reply || reply.status !== "current" || !reply.document || checkedDoc !== doc || saveStatus !== "saved" || active === null) return null;
  if (session.override !== null) return null; // a level being dragged is not the design that was checked
  if (reply.revision !== undefined && reply.revision !== checkedRevision) return null;
  return reply.document.options.find((o) => o.option === active) ?? null;
}
