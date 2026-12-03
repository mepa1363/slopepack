// Chat in the Yard HUD (M6-04, spec §7.4, ADR 0025). The server turns the homeowner's words into a
// checked chat `batch` (every number grounded in their text). It arrives as a pending diff: a ghost
// preview, then Accept (one `batch` in the log, origin "chat") or Reject (nothing). This module
// computes no numbers; the ghost is the document after the server's own op. No DOM.
import { applyOp } from "../doc/apply.ts";
import { canonicalJson } from "../doc/canonical.ts";
import type { Doc } from "../doc/document.ts";
import * as copy from "./copy.ts";

export interface Proposal { outcome: "proposed"; text: string; batch: { op: "batch"; origin: string; op_id: string; ops: unknown[] }; objects: string[] }
export interface Ghost { doc: Doc; added: string[]; changed: string[]; removed: string[] }

/** Chat is shown only when the server says it is available; otherwise it is hidden with the reason. */
export function chatVisibility(status: { available: boolean; reason: string | null }): { visible: boolean; reason: string | null } {
  return status.available ? { visible: true, reason: null } : { visible: false, reason: status.reason ?? copy.chatOff };
}

const items = (doc: Doc): Map<string, string> =>
  new Map([...doc.features, ...doc.objects, ...doc.stamps, ...doc.brushes, ...doc.plants].map((i) => [i.id, canonicalJson(i)]));

export class ChatSession {
  pending: Proposal | null = null;
  /** Why the last accept was dropped (shown to the user), or null. */
  lastProblem: string | null = null;

  propose(p: Proposal): void {
    if (p.outcome !== "proposed" || p.batch?.op !== "batch" || p.batch.origin !== "chat") {
      throw new RangeError("only a proposed chat batch can be pending");
    }
    this.pending = p;
    this.lastProblem = null;
  }

  /** The document with the pending change applied, and which ids it adds, changes and removes. */
  ghost(doc: Doc): Ghost | null {
    if (this.pending === null) return null;
    let next: Doc;
    try {
      next = applyOp(doc, this.pending.batch);
    } catch {
      this.pending = null; // the design moved on: the proposal no longer fits
      this.lastProblem = copy.chatStale;
      return null;
    }
    const before = items(doc), after = items(next);
    return {
      doc: next,
      added: [...after.keys()].filter((id) => !before.has(id)),
      removed: [...before.keys()].filter((id) => !after.has(id)),
      changed: [...after.keys()].filter((id) => before.has(id) && before.get(id) !== after.get(id)),
    };
  }

  /** Dispatch the one batch. If it no longer applies it is dropped and `lastProblem` says so. */
  accept(sync: { dispatch(op: unknown): void }): void {
    const p = this.pending;
    if (p === null) throw new Error("nothing to accept");
    this.pending = null;
    try {
      sync.dispatch(p.batch);
    } catch (err) {
      this.lastProblem = copy.chatStale;
      throw err;
    }
  }

  reject(): void {
    this.pending = null;
  }
}
