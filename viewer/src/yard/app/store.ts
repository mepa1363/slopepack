// The app store (APP-01): the design document through Sync (optimistic apply, autosave, rebase),
// plus selection, active verb and tool, look and tier. Plain TypeScript so node can test it; the
// HUD wraps `subscribe` in a Solid signal. Every number in `doc` is the engine's or a labelled preview.
import { emptyDoc, liveIds, type Doc } from "../doc/document.ts";
import { activeAfter, type Slot } from "../hud/options-model.ts";
import type { Status, Sync } from "../engine/sync.ts";
import type { VerbId } from "../hud/keys.ts";
import type { Look } from "../render/post-plan.ts";
import type { Tier } from "../render/tiers.ts";

export interface AppState {
  readonly ready: boolean;
  readonly doc: Doc;
  /** Bumps on every change, so a layer can tell whether it is up to date. */
  readonly version: number;
  /** The option being edited (null before load). */
  readonly active: Slot | null;
  /** Sync's save status: saved, dirty, saving, retrying or offline. */
  readonly saveStatus: Status;
  readonly verb: VerbId;
  readonly selection: readonly string[];
  readonly tool: string | null;
  readonly look: Look;
  readonly tier: Tier;
}

export interface Store {
  readonly state: AppState;
  readonly sync: Sync;
  load(): Promise<void>;
  /** Apply an op now; Sync posts it after the debounce. Throws when the document refuses it. */
  dispatch(op: unknown): void;
  undo(): void;
  redo(): void;
  /** Re-read the document from Sync after it changed without us (a rebase). */
  refresh(): void;
  setVerb(verb: VerbId): void;
  /** Switch option; clears the selection (items of another option are not edited together). */
  setActive(slot: Slot): void;
  select(ids: readonly string[]): void;
  setTool(tool: string | null): void;
  /** Leave the armed tool: runs the cancel hook (see `bindTools`), then clears it. No-op when none is armed. */
  disarm(): void;
  /** Installed by `bindTools`: cancels the armed tool. */
  setCancelHook(hook: (() => void) | null): void;
  setLook(look: Look): void;
  subscribe(listener: () => void): () => void;
}

export function createStore(sync: Sync, tier: Tier): Store {
  let state: AppState = {
    ready: false, doc: emptyDoc(), version: 0, active: null, saveStatus: "saved", verb: "shape", selection: [], tool: null, look: "stylized", tier,
  };
  const listeners = new Set<() => void>();
  let cancelHook: (() => void) | null = null;
  let busy = false; // our own calls notify once, not twice, when Sync reports the same change
  const set = (patch: Partial<AppState>): void => {
    state = { ...state, ...patch, version: state.version + 1 };
    for (const listener of [...listeners]) listener();
  };
  const fromSync = (): Partial<AppState> => {
    const doc = sync.history.doc;
    const live = liveIds(doc);
    return { doc, active: activeAfter(doc, state.active), saveStatus: sync.status, selection: state.selection.filter((id) => live.has(id)) };
  };
  const mine = (fn: () => void): void => {
    busy = true;
    try { fn(); } finally { busy = false; }
  };
  // Sync changes on its own (a rebase after a 409, an engine value, a refused op): show them.
  sync.onChange = () => { if (!busy) set(fromSync()); };
  const disarm = (): void => {
    if (state.tool === null) return;
    cancelHook?.();
    set({ tool: null });
  };
  return {
    get state() { return state; },
    sync,
    async load() {
      await sync.load();
      set({ ...fromSync(), ready: true });
    },
    dispatch(op) {
      if (!state.ready) throw new Error("design not loaded");
      mine(() => sync.dispatch(op));
      set(fromSync());
    },
    undo() { mine(() => sync.undo()); set(fromSync()); },
    redo() { mine(() => sync.redo()); set(fromSync()); },
    refresh() { set(fromSync()); },
    setVerb(verb) { disarm(); set({ verb, tool: null }); },
    setActive(slot) { disarm(); set({ active: slot, selection: [] }); },
    select(ids) { set({ selection: [...ids] }); },
    setTool(tool) { set({ tool }); },
    disarm,
    setCancelHook(hook) { cancelHook = hook; },
    setLook(look) { set({ look }); },
    subscribe(listener) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
  };
}
