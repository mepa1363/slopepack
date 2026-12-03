// State the compare Panel and its scene layer share (SURF-compare): the pending chat proposal, the
// scrub preview and the linked camera. One instance per store, so both find the same one. No three, no Solid.
import type { Doc } from "../../../doc/document.ts";
import { ChatSession, type Ghost, type Proposal } from "../../../hud/chat-model.ts";
import { CameraLink } from "../../../hud/camera-link.ts";
import { commitScrub, scrubDoc } from "../../../hud/history-model.ts";
import type { Store } from "../../store.ts";

export interface CompareState {
  readonly link: CameraLink;
  readonly session: ChatSession;
  pending(): Proposal | null;
  /** The pending change as a ghost against the live document; drops a proposal that no longer fits. */
  ghost(): Ghost | null;
  preview(): Doc | null;
  problem(): string | null;
  propose(p: Proposal): void;
  clearProblem(): void;
  accept(): void;
  reject(): void;
  previewAt(k: number): void;
  commit(k: number): void;
  /** Leaving the verb drops the pending change and any preview. */
  leave(): void;
  subscribe(listener: () => void): () => void;
}

const states = new WeakMap<Store, CompareState>();

export function stateFor(store: Store): CompareState {
  const found = states.get(store);
  if (found) return found;
  const session = new ChatSession();
  const listeners = new Set<() => void>();
  let preview: Doc | null = null;
  let problem: string | null = null;
  let cached: { doc: Doc; pending: Proposal | null; ghost: Ghost | null } | null = null;
  const notify = (): void => { for (const l of [...listeners]) l(); };
  const state: CompareState = {
    link: new CameraLink(),
    session,
    pending: () => session.pending,
    ghost() {
      const doc = store.state.doc, pending = session.pending;
      if (cached && cached.doc === doc && cached.pending === pending) return cached.ghost;
      const g = session.ghost(doc);
      if (g === null && session.lastProblem !== null) problem = session.lastProblem;
      cached = { doc, pending: session.pending, ghost: g };
      return g;
    },
    clearProblem() { problem = null; session.lastProblem = null; },
    preview: () => preview,
    problem: () => problem ?? session.lastProblem,
    propose(p) { problem = null; session.propose(p); notify(); },
    accept() {
      try {
        session.accept({ dispatch: (op) => store.dispatch(op) });
        problem = null;
      } catch {
        problem = session.lastProblem; // the batch no longer fits: the session set the reason
      }
      if (problem === null) store.sync.flush();
      notify();
    },
    reject() { session.reject(); problem = null; session.lastProblem = null; notify(); },
    previewAt(k) { preview = scrubDoc(store.sync.history, k); notify(); },
    commit(k) {
      commitScrub(store.sync.history, store.sync, k);
      preview = null;
      notify();
    },
    leave() { session.reject(); preview = null; notify(); },
    subscribe(listener) { listeners.add(listener); return () => { listeners.delete(listener); }; },
  };
  states.set(store, state);
  return state;
}
